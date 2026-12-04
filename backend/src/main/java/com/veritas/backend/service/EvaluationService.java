package com.veritas.backend.service;

import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.RubricRule;
import com.veritas.backend.model.Submission;
import com.veritas.backend.repository.AssignmentRepository;
import com.veritas.backend.repository.SubmissionRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import java.util.*;

/** Compares all submissions of one assignment with each other and applies the rubric. */
@Service
public class EvaluationService {

    private static final Logger log = LoggerFactory.getLogger(EvaluationService.class);

    /** Pairs below this percentage stay out of the pair list. Scores are stored in all cases. */
    private static final double PAIR_THRESHOLD = 20.0;
    // The limits of many-to-many in ai-engine/routers/compare.py.
    private static final int MAX_DOCUMENTS = 300;
    private static final int MAX_TOTAL_TEXT = 6_000_000;
    private static final int MAX_NAME = 500;
    private static final String DEGRADED_NOTE = " Basic word overlap only: the AI engine was not available.";

    /** How well the texts support the scores. Keys of notes are the two submission ids, smaller id first. */
    private record Evidence(Map<List<Long>, String> weakPairs, Set<Long> tooShort) {}

    private final ClassroomService classroomService;
    private final AssignmentRepository assignmentRepository;
    private final SubmissionRepository submissionRepository;
    private final AiEngineClient aiEngineClient;
    private final RubricService rubricService;
    private final AuditLedgerService auditLedgerService;
    private final TransactionTemplate transaction;

    public EvaluationService(ClassroomService classroomService, AssignmentRepository assignmentRepository,
                             SubmissionRepository submissionRepository, AiEngineClient aiEngineClient,
                             RubricService rubricService, AuditLedgerService auditLedgerService,
                             TransactionTemplate transaction) {
        this.classroomService = classroomService;
        this.assignmentRepository = assignmentRepository;
        this.submissionRepository = submissionRepository;
        this.aiEngineClient = aiEngineClient;
        this.rubricService = rubricService;
        this.auditLedgerService = auditLedgerService;
        this.transaction = transaction;
    }

    /** With demoOnly, rows of real people take no part. A demo caller must not learn anything about them. */
    public Map<String, Object> evaluateAssignmentCohort(Long assignmentId, boolean demoOnly) {
        Assignment assignment = classroomService.getAssignment(assignmentId);
        List<RubricRule> rules = classroomService.getRubricRules(assignmentId);

        List<Submission> candidates = new ArrayList<>();
        List<Map<String, Object>> skipped = new ArrayList<>();
        for (Submission sub : classroomService.getSubmissions(assignmentId)) {
            if (sub.isErased() || (demoOnly && !sub.isDemo())) continue;
            if (sub.getRawText() == null || sub.getRawText().isBlank()) {
                skipped.add(skip(sub, "The submission has no text."));
            } else if (!auditLedgerService.mayReseal(sub)) {
                skipped.add(skip(sub, "The record does not match its ledger seal. A new seal would hide the change."));
            } else {
                candidates.add(sub);
            }
        }

        Map<String, Object> response = new HashMap<>();
        response.put("assignment", assignment);
        response.put("skipped", skipped);
        if (candidates.size() < 2) {
            response.put("message", "An evaluation compares submissions with each other. It needs at least two submissions with text.");
            response.put("status", "NOT_EVALUATED");
            response.put("evaluated_count", 0);
            response.put("evaluated_submissions", List.of());
            return response;
        }

        checkLimits(candidates);

        List<Map<String, Object>> documents = new ArrayList<>();
        for (Submission sub : candidates) {
            Map<String, Object> doc = new HashMap<>();
            doc.put("id", String.valueOf(sub.getId()));
            String name = sub.getStudentName() + " (" + (sub.getFilename() != null ? sub.getFilename() : "document") + ")";
            doc.put("name", name.length() > MAX_NAME ? name.substring(0, MAX_NAME) : name);
            doc.put("text", sub.getRawText());
            doc.put("timestamp", sub.getSubmittedAt() != null ? sub.getSubmittedAt().toString() : null);
            documents.add(doc);
        }

        // This call can take a minute, so it runs outside the transaction.
        Map<String, Object> analysis = aiEngineClient.compareCohort(documents, pairThreshold(rules));
        Evidence evidence = readEvidence(analysis);
        double[][] matrix = readMatrix(analysis.get("similarity_matrix"), candidates.size());
        boolean degraded = Boolean.TRUE.equals(analysis.get("degraded"));

        List<Submission> evaluated = transaction.execute(status -> {
            List<Submission> saved = store(candidates, matrix, evidence, assignment, rules, degraded, skipped);
            assignment.setStatus("EVALUATED");
            assignmentRepository.save(assignment);
            return saved;
        });
        log.info("Evaluated {} submissions of assignment {} (degraded={})", evaluated.size(), assignmentId, degraded);

        response.put("evaluated_submissions", evaluated);
        response.put("evaluated_count", evaluated.size());
        response.put("cohort_matrix_analysis", analysis);
        response.put("degraded", degraded);
        if (degraded) response.put("degradedReason", analysis.get("degradedReason"));
        response.put("status", "EVALUATED");
        return response;
    }

    private List<Submission> store(List<Submission> candidates, double[][] matrix, Evidence evidence, Assignment assignment,
                                   List<RubricRule> rules, boolean degraded, List<Map<String, Object>> skipped) {
        // Read the rows again. A person can review or erase a submission while the engine runs.
        List<Submission> current = new ArrayList<>();
        for (Submission candidate : candidates) {
            Submission row = submissionRepository.findLockedById(candidate.getId()).orElse(null);
            boolean unchanged = row != null && !row.isErased() && candidate.getRawText().equals(row.getRawText());
            if (!unchanged) skipped.add(skip(candidate.getId(), "The submission changed during the evaluation."));
            current.add(unchanged ? row : null);
        }

        List<Submission> saved = new ArrayList<>();
        for (int i = 0; i < current.size(); i++) {
            Submission sub = current.get(i);
            if (sub == null) continue;
            int best = -1;
            for (int j = 0; j < current.size(); j++) {
                if (j != i && current.get(j) != null && (best < 0 || matrix[i][j] > matrix[i][best])) best = j;
            }
            if (best < 0) continue;

            double score = Math.round(matrix[i][best] * 100.0) / 100.0;
            boolean hasMatch = score > 0;
            if (!hasMatch && evidence.tooShort().contains(sub.getId())) {
                // A score of 0 would look like original work.
                String why = "The text is too short to compare. It has no score.";
                sub.setSimilarityScore(null);
                sub.setTopMatchId(null);
                sub.setTopMatchName(null);
                sub.setTopMatchScore(null);
                sub.setEvaluatedResult(null, null, why);
                sub.setStatus(Submission.PENDING);
                auditLedgerService.sealSubmission(sub);
                submissionRepository.save(sub);
                skipped.add(skip(sub, why));
                continue;
            }
            sub.setSimilarityScore(score);
            sub.setTopMatchId(hasMatch ? current.get(best).getId() : null);
            sub.setTopMatchName(hasMatch ? current.get(best).getStudentName() : null);
            sub.setTopMatchScore(hasMatch ? score : null);

            RubricService.GradingResult grade = rubricService.evaluate(score, assignment.getMaxMarks(), rules);
            String weakness = evidence.weakPairs().get(pairKey(sub.getId(), current.get(best).getId()));
            if (weakness != null) grade = withoutDeduction(grade, score, weakness);
            sub.setEvaluatedResult(grade.getFinalMarks(), grade.getDeductedMarks(), reason(grade.getPenaltyReason(), degraded));
            sub.applyReviewDecision(assignment.maxMarksOrDefault());
            sub.setStatus(grade.getStatus());
            // The latest reviewDecision stays and still controls the marks. Only a person changes it.
            auditLedgerService.sealSubmission(sub);
            saved.add(submissionRepository.save(sub));
        }
        return saved;
    }

    /** Weak evidence never costs marks. A person must look at it when the rubric would deduct marks. */
    private static RubricService.GradingResult withoutDeduction(RubricService.GradingResult grade, double score, String weakness) {
        boolean needsPerson = grade.getDeductedMarks() > 0;
        String reason = String.format(Locale.ROOT, "Weak evidence: similarity of %.1f%% is not reliable. No marks deducted.%s %s",
                score, needsPerson ? " A person must compare the texts." : "", weakness);
        return new RubricService.GradingResult(grade.getFinalMarks() + grade.getDeductedMarks(), 0.0, reason,
                needsPerson ? Submission.FLAGGED : grade.getStatus());
    }

    /** The engine gives the evidence only for listed pairs, so each score that can cost marks must be listed. */
    private static double pairThreshold(List<RubricRule> rules) {
        return rules.stream()
                .filter(r -> r.getDeductionPoints() > 0 || Boolean.TRUE.equals(r.getIsZeroFail()))
                .mapToDouble(RubricRule::getMinSimilarity).min().stream()
                .map(lowest -> Math.min(lowest, PAIR_THRESHOLD)).findFirst().orElse(PAIR_THRESHOLD);
    }

    /** The word-overlap fallback has no such limits, so a check here keeps it from hiding the problem. */
    private static void checkLimits(List<Submission> candidates) {
        if (candidates.size() > MAX_DOCUMENTS) {
            throw overLimit("This assignment has " + candidates.size() + " submissions. One evaluation can compare at most " + MAX_DOCUMENTS + ".");
        }
        List<Long> tooLong = candidates.stream().filter(s -> s.getRawText().length() > ClassroomService.MAX_TEXT).map(Submission::getId).toList();
        if (!tooLong.isEmpty()) {
            throw overLimit("Submissions " + tooLong + " have more than " + ClassroomService.MAX_TEXT + " characters. No score was changed.");
        }
        long total = candidates.stream().mapToLong(s -> s.getRawText().length()).sum();
        if (total > MAX_TOTAL_TEXT) {
            throw overLimit("The submissions have " + total + " characters in total. One evaluation can compare at most " + MAX_TOTAL_TEXT + ".");
        }
    }

    private static ResponseStatusException overLimit(String detail) {
        return new ResponseStatusException(HttpStatus.UNPROCESSABLE_CONTENT, detail);
    }

    private static List<Long> pairKey(Long a, Long b) {
        return List.of(Math.min(a, b), Math.max(a, b));
    }

    private static Evidence readEvidence(Map<String, Object> analysis) {
        Map<List<Long>, String> weakPairs = new HashMap<>();
        if (analysis.get("flagged_pairs") instanceof List<?> pairs) {
            for (Object item : pairs) {
                if (item instanceof Map<?, ?> pair && pair.get("evidence") instanceof Map<?, ?> evidence
                        && evidence.get("level") != null && !"adequate".equals(evidence.get("level"))) {
                    String note = evidence.get("note") instanceof String text ? text : "The texts are too short to judge.";
                    // The engine can quote a document name. It holds a student name, and other students read this reason.
                    for (String key : List.of("doc_a_name", "doc_b_name")) {
                        note = note.replace("'" + pair.get(key) + "'", "one of the texts");
                    }
                    weakPairs.put(pairKey(id(pair.get("doc_a_id")), id(pair.get("doc_b_id"))), note.length() > 110
                            ? note.substring(0, 107) + "..." : note);
                }
            }
        }
        Set<Long> tooShort = new HashSet<>();
        if (analysis.get("summary") instanceof Map<?, ?> summary && summary.get("low_evidence_documents") instanceof List<?> documents) {
            for (Object item : documents) if (item instanceof Map<?, ?> doc) tooShort.add(id(doc.get("id")));
        }
        return new Evidence(weakPairs, tooShort);
    }

    /** The engine returns the ids that this class sent. */
    private static Long id(Object value) {
        return Long.valueOf(String.valueOf(value));
    }

    private static String reason(String text, boolean degraded) {
        String note = degraded ? DEGRADED_NOTE : "";
        int room = 255 - note.length();
        return (text.length() > room ? text.substring(0, room) : text) + note;
    }

    /** A matrix with the wrong size would give scores to the wrong students. */
    private static double[][] readMatrix(Object value, int size) {
        if (value instanceof List<?> rows && rows.size() == size) {
            double[][] matrix = new double[size][size];
            boolean complete = true;
            for (int i = 0; i < size && complete; i++) {
                complete = rows.get(i) instanceof List<?> row && row.size() == size && row.stream().allMatch(Number.class::isInstance);
                for (int j = 0; complete && j < size; j++) {
                    matrix[i][j] = ((Number) ((List<?>) rows.get(i)).get(j)).doubleValue();
                }
            }
            if (complete) return matrix;
        }
        throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "The AI engine sent an incomplete similarity matrix. No score was stored.");
    }

    private static Map<String, Object> skip(Submission sub, String reason) {
        return skip(sub.getId(), reason);
    }

    private static Map<String, Object> skip(Long id, String reason) {
        return Map.of("submissionId", id, "reason", reason);
    }
}
