package com.veritas.backend.service;

import com.sun.net.httpserver.HttpServer;
import com.veritas.backend.IntegrationTest;
import com.veritas.backend.config.DataInitializer;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.ReviewDecision;
import com.veritas.backend.model.Submission;
import com.veritas.backend.repository.*;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/** Seals, evaluation, and seeding against a real database. */
class LedgerPersistenceTest extends IntegrationTest {

    private static final String TEXT = "Raft elects one leader for each term. The leader copies its log. Followers vote once.";

    @Autowired private AuditLedgerService ledger;
    @Autowired private EvaluationService evaluation;
    @Autowired private RubricService rubrics;
    @Autowired private SubmissionRepository submissions;
    @Autowired private AssignmentRepository assignments;
    @Autowired private ClassroomRepository classrooms;
    @Autowired private RubricRuleRepository rubricRules;
    @Autowired private DataInitializer initializer;
    @Autowired private JdbcTemplate jdbc;
    @Autowired private EntityManager entityManager;
    @Autowired private TransactionTemplate transaction;

    private Submission reload(Submission submission) {
        entityManager.clear();
        return submissions.findById(submission.getId()).orElseThrow();
    }

    private Object integrity(Submission submission) {
        return ledger.verifyIntegrity(reload(submission)).get("integrityStatus");
    }

    @Test
    void sealSurvivesSaveClearAndReload() {
        // Many rows, because a rounding error of the timestamp shows only for some nanosecond values.
        Assignment assignment = newAssignment();
        for (int i = 0; i < 20; i++) {
            Submission saved = submit(assignment, "Student " + i, TEXT + i);
            transaction.executeWithoutResult(status -> {
                Submission loaded = submissions.findById(saved.getId()).orElseThrow();
                entityManager.clear();
                assertEquals("VALID", ledger.verifyIntegrity(loaded).get("integrityStatus"));
            });
            assertEquals("VALID", integrity(saved));
        }
    }

    @Test
    void sealSurvivesEvaluation() {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "First Student", TEXT);
        Submission b = submit(assignment, "Second Student", TEXT);
        String before = a.getLedgerHash();

        Map<String, Object> result = evaluation.evaluateAssignmentCohort(assignment.getId(), false);

        assertEquals(2, result.get("evaluated_count"));
        assertEquals(true, result.get("degraded"));
        Submission stored = reload(a);
        assertNotEquals(before, stored.getLedgerHash());
        assertEquals("VALID", integrity(a));
        assertEquals("VALID", integrity(b));
        assertEquals(100.0, stored.getSimilarityScore());
        assertEquals("Second Student", stored.getTopMatchName());
        assertEquals(100.0, stored.getTopMatchScore());
        assertEquals(Submission.FLAGGED, stored.getStatus());
        assertTrue(stored.getPenaltyReason().contains("Basic word overlap"));
    }

    @Test
    void changeInTheDatabaseIsDetectedAndNotResealed() {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "First Student", TEXT);
        submit(assignment, "Second Student", TEXT);
        submit(assignment, "Third Student", TEXT);
        jdbc.update("update submissions set raw_text = ? where id = ?", TEXT + " Added later.", a.getId());

        Map<String, Object> check = ledger.verifyIntegrity(reload(a));
        assertEquals(false, check.get("isCryptographicallyValid"));
        assertEquals(true, check.get("tamperDetected"));

        assertEquals(2, evaluation.evaluateAssignmentCohort(assignment.getId(), false).get("evaluated_count"));
        assertEquals("TAMPERED", integrity(a), "An evaluation must not hide the change");
    }

    @Test
    void evaluationSkipsBlankTextAndNeedsTwoDocuments() {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "First Student", TEXT);
        Submission blank = submissions.save(new Submission(assignment.getId(), "Blank Student", null, "b.txt", "  "));

        assertEquals(0, evaluation.evaluateAssignmentCohort(assignment.getId(), false).get("evaluated_count"));
        assertNull(reload(a).getSimilarityScore());

        submit(assignment, "Second Student", "Nothing here matches that other work");
        assertEquals(2, evaluation.evaluateAssignmentCohort(assignment.getId(), false).get("evaluated_count"));
        assertEquals(Submission.PENDING, reload(blank).getStatus());
        assertNull(reload(blank).getSimilarityScore());
        assertEquals(0.0, reload(a).getSimilarityScore());
        assertNull(reload(a).getTopMatchName());
    }

    @Test
    void evaluationKeepsTheHumanDecision() {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "First Student", TEXT);
        submit(assignment, "Second Student", TEXT);
        a = reload(a);
        a.setReviewDecision(ReviewDecision.DISMISSED);
        submissions.save(a);

        evaluation.evaluateAssignmentCohort(assignment.getId(), false);
        assertEquals(ReviewDecision.DISMISSED, reload(a).getReviewDecision());
        assertEquals(100.0, reload(a).getFinalMarks());
        assertEquals("VALID", integrity(a));
    }

    /** Runs the evaluation against a local server that sends this answer. */
    private Map<String, Object> evaluateWithEngine(Assignment assignment, int engineStatus, String answer) throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        server.createContext("/", exchange -> {
            exchange.getRequestBody().readAllBytes();
            byte[] bytes = answer.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "application/json");
            exchange.sendResponseHeaders(engineStatus, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        server.start();
        try {
            return new EvaluationService(classroomService, assignments, submissions,
                    new AiEngineClient("http://127.0.0.1:" + server.getAddress().getPort()), rubrics, ledger, transaction)
                    .evaluateAssignmentCohort(assignment.getId(), false);
        } finally {
            server.stop(0);
        }
    }

    @Test
    void evaluationUsesTheMatrixOfTheEngine() throws Exception {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "First Student", TEXT);
        Submission b = submit(assignment, "Second Student", TEXT);
        Submission c = submit(assignment, "Third Student", TEXT);

        Map<String, Object> result = evaluateWithEngine(assignment, 200, "{\"similarity_matrix\":[[100,12.5,70],[3,100,41.25],[0,0,100]]}");
        assertEquals(false, result.get("degraded"));
        assertEquals(70.0, reload(a).getSimilarityScore());
        assertEquals("Third Student", reload(a).getTopMatchName());
        assertEquals(41.25, reload(b).getTopMatchScore());
        assertEquals(75.0, reload(b).getFinalMarks());
        assertNull(reload(c).getTopMatchName());

        // A bad answer must not change scores, and the fallback must not hide it.
        assertEquals(502, assertThrows(ResponseStatusException.class,
                () -> evaluateWithEngine(assignment, 200, "{\"similarity_matrix\":[[100,1]]}")).getStatusCode().value());
        ResponseStatusException rejected = assertThrows(ResponseStatusException.class,
                () -> evaluateWithEngine(assignment, 422, "{\"detail\":[{\"type\":\"value_error\",\"loc\":[\"body\"],\"msg\":\"Too many documents\"}]}"));
        assertEquals(422, rejected.getStatusCode().value());
        assertTrue(rejected.getReason().contains("Too many documents"));
        assertEquals(70.0, reload(a).getSimilarityScore());
    }

    @Test
    void weakEvidenceNeverCostsMarks() throws Exception {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "First Student", TEXT);
        Submission b = submit(assignment, "Second Student", TEXT);
        Submission tiny = submit(assignment, "Third Student", "Yes.");
        evaluateWithEngine(assignment, 200, """
                {"similarity_matrix":[[100,90,0],[5,100,0],[0,0,100]],
                 "flagged_pairs":[{"doc_a_id":"%d","doc_b_id":"%d","similarity_score":90,"time_delta_minutes":null,
                                   "doc_a_name":"First Student (work.txt)","doc_b_name":"Second Student (work.txt)",
                                   "evidence":{"level":"low","note":"'Second Student (work.txt)' has only 15 comparable words."}}],
                 "summary":{"low_evidence_documents":[{"id":"%d","word_count":1}]}}""".formatted(a.getId(), b.getId(), tiny.getId()));

        Submission stored = reload(a);
        assertEquals(100.0, stored.getFinalMarks());
        assertEquals(0.0, stored.getRubricDeductions());
        assertEquals(Submission.FLAGGED, stored.getStatus(), "A person must look at it");
        assertTrue(stored.getPenaltyReason().contains("Weak evidence") && stored.getPenaltyReason().contains("only 15 comparable words"));
        assertFalse(stored.getPenaltyReason().contains("Second Student"), "A student reads this reason");
        assertEquals(Submission.EVALUATED, reload(b).getStatus());
        assertEquals(Submission.PENDING, reload(tiny).getStatus());
        assertNull(reload(tiny).getSimilarityScore(), "0 would look like original work");
        assertTrue(reload(tiny).getPenaltyReason().contains("too short"));
        assertEquals("VALID", integrity(tiny));
    }

    @Test
    void evaluationOverTheLimitIsRejectedAndNotDegraded() {
        Assignment assignment = newAssignment();
        String large = "word ".repeat(ClassroomService.MAX_TEXT / 5);
        for (int i = 0; i < 13; i++) submissions.save(new Submission(assignment.getId(), "Student " + i, null, "a.txt", large));
        submissions.findByAssignmentIdOrderByIdAsc(assignment.getId()).forEach(s -> {
            ledger.sealSubmission(s);
            submissions.save(s);
        });

        // The AI engine of this context is down, so a missing check would give a degraded result here.
        ResponseStatusException ex = assertThrows(ResponseStatusException.class, () -> evaluation.evaluateAssignmentCohort(assignment.getId(), false));
        assertEquals(422, ex.getStatusCode().value());
        assertTrue(ex.getReason().contains("6500000 characters"), ex.getReason());
        assertTrue(submissions.findByAssignmentIdOrderByIdAsc(assignment.getId()).stream().allMatch(s -> s.getSimilarityScore() == null));
        assertEquals(413, assertThrows(ResponseStatusException.class, () -> submit(assignment, "Too Long", large + "x")).getStatusCode().value());
    }

    @Test
    void secondStartDoesNotSeedOrRemoveAnything() {
        long classroomsBefore = classrooms.count();
        long submissionsBefore = submissions.count();
        long rulesBefore = rubricRules.count();
        initializer.run();
        assertEquals(classroomsBefore, classrooms.count());
        assertEquals(submissionsBefore, submissions.count());
        assertEquals(rulesBefore, rubricRules.count());
    }

    @Test
    void inventedScoresOfOlderVersionsAreReset() {
        Submission row = submit(newAssignment(), "Old Demo", TEXT);
        jdbc.update("update submissions set penalty_reason = 'Clean Pass (Verified Ledger)', status = 'EVALUATED', "
                + "similarity_score = 6.2, final_marks = 98, demo = null, erased = null, seal_version = null where id = ?", row.getId());

        initializer.run();

        Submission stored = reload(row);
        assertEquals(Submission.PENDING, stored.getStatus());
        assertNull(stored.getSimilarityScore());
        assertNull(stored.getFinalMarks());
        assertTrue(stored.isDemo());
        assertFalse(stored.isErased());
        assertEquals("VALID", integrity(row));
        Long classroomId = assignments.findById(row.getAssignmentId()).orElseThrow().getClassroomId();
        assertFalse(classrooms.findById(classroomId).orElseThrow().isDemo(), "Only the seeded classroom gets the label");
    }

    @Test
    void demoSubmissionsAreLabelled() {
        List<Submission> demo = submissions.findAll().stream().filter(s -> "arjun.p@cs.university.edu".equals(s.getStudentEmail())).toList();
        assertFalse(demo.isEmpty());
        assertTrue(demo.stream().allMatch(Submission::isDemo));
        assertTrue(demo.stream().allMatch(s -> "VALID".equals(integrity(s))));
    }
}
