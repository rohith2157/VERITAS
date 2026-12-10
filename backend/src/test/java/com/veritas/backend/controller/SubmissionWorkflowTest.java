package com.veritas.backend.controller;

import com.jayway.jsonpath.JsonPath;
import com.veritas.backend.IntegrationTest;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Submission;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;
import java.util.Map;

import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class SubmissionWorkflowTest extends IntegrationTest {

    private static final String TEXT = "Raft elects one leader for each term and the leader copies its log.";

    @Autowired private JdbcTemplate jdbc;

    @Test
    void submitStoresAPendingSubmission() throws Exception {
        Long id = newAssignment().getId();
        mvc.perform(json(post("/api/classrooms/assignments/{id}/submit", id), "{\"studentName\":\"Mei Lin\",\"rawText\":\"Some work\\u0000\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("PENDING")))
                .andExpect(jsonPath("$.similarityScore", nullValue()))
                .andExpect(jsonPath("$.finalGrade", nullValue()))
                .andExpect(jsonPath("$.studentEmail", nullValue()))
                .andExpect(jsonPath("$.rawText", is("Some work")))
                .andExpect(jsonPath("$.demo", is(false)))
                .andExpect(jsonPath("$.erased", is(false)))
                .andExpect(jsonPath("$.reviewDecision", nullValue()))
                .andExpect(jsonPath("$", hasKey("topMatchName")))
                .andExpect(jsonPath("$", hasKey("topMatchScore")));
        for (String text : List.of("\"\"", "\"  \\n\"", "null")) {
            mvc.perform(json(post("/api/classrooms/assignments/{id}/submit", id), "{\"studentName\":\"A\",\"rawText\":" + text + "}"))
                    .andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail", containsString("no text")));
        }
        mvc.perform(json(post("/api/classrooms/assignments/999999/submit"), "{\"rawText\":\"x\"}")).andExpect(status().isNotFound());
    }

    @Test
    void reviewsAreNewestFirstAndSetTheDecision() throws Exception {
        Submission sub = submit(newAssignment(), "Mei Lin", TEXT);
        String token = bearer("faculty");
        String path = "/api/submissions/" + sub.getId() + "/reviews";
        mvc.perform(json(post(path), "{\"decision\":\"NEEDS_INFO\",\"note\":\"Ask for drafts\"}").header("Authorization", token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.reviewerName", is("Real faculty")));
        mvc.perform(json(post(path), "{\"decision\":\"DISMISSED\"}").header("Authorization", token)).andExpect(status().isOk());
        mvc.perform(json(post(path), "{\"decision\":\"GUILTY\"}").header("Authorization", token)).andExpect(status().isBadRequest());
        mvc.perform(get(path).header("Authorization", token)).andExpect(status().isOk())
                .andExpect(jsonPath("$[*].decision", contains("DISMISSED", "NEEDS_INFO")))
                .andExpect(jsonPath("$[1].note", is("Ask for drafts")))
                .andExpect(jsonPath("$[0].keys()", containsInAnyOrder("id", "decision", "note", "reviewerName", "createdAt")));
        mvc.perform(get("/api/classrooms/assignments/{id}/submissions", sub.getAssignmentId()).header("Authorization", bearer("faculty")))
                .andExpect(jsonPath("$[0].reviewDecision", is("DISMISSED")));
        mvc.perform(get("/api/submissions/999999/reviews").header("Authorization", bearer("faculty"))).andExpect(status().isNotFound());
    }

    @Test
    void eraseRemovesPersonalDataAndKeepsATombstone() throws Exception {
        Assignment assignment = newAssignment();
        Submission erased = submit(assignment, "Zebulon Quist", TEXT);
        Submission peer = submit(assignment, "Mei Lin", TEXT);
        String token = bearer("faculty");
        String evaluate = "/api/classrooms/assignments/" + assignment.getId() + "/evaluate";
        mvc.perform(post(evaluate).header("Authorization", token)).andExpect(status().isOk()).andExpect(jsonPath("$.evaluated_count", is(2)));

        String erase = "/api/submissions/" + erased.getId() + "/erase";
        String body = mvc.perform(json(post(erase), "{\"reason\":\"Student request\"}").header("Authorization", token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status", is("ERASED")))
                .andExpect(jsonPath("$.erasedAt").exists()).andReturn().getResponse().getContentAsString();
        String tombstone = JsonPath.read(body, "$.tombstoneHash");
        assertTrue(tombstone.matches("0x[0-9a-f]{64}"));

        for (Map<String, Object> row : jdbc.queryForList("select * from submissions where assignment_id = ?", assignment.getId())) {
            assertFalse(row.toString().toLowerCase().contains("quist"), "Personal data is left in " + row);
        }
        String verify = "/api/classrooms/submissions/" + erased.getId() + "/verify";
        mvc.perform(get(verify).header("Authorization", token)).andExpect(jsonPath("$.erased", is(true))).andExpect(jsonPath("$.integrityStatus", is("ERASED")))
                .andExpect(jsonPath("$.tamperDetected", is(false))).andExpect(jsonPath("$.tombstoneHash", is(tombstone)));
        mvc.perform(get("/api/classrooms/submissions/{id}/verify", peer.getId()).header("Authorization", bearer("faculty"))).andExpect(jsonPath("$.integrityStatus", is("VALID")));
        mvc.perform(get("/api/classrooms/submissions/{id}/merkle", erased.getId()).header("Authorization", bearer("faculty"))).andExpect(status().isOk());
        mvc.perform(get("/api/classrooms/assignments/{a}/submissions/{id}/certificate", assignment.getId(), erased.getId()).header("Authorization", bearer("faculty"))).andExpect(status().isGone());
        mvc.perform(json(post("/api/submissions/" + erased.getId() + "/reviews"), "{\"decision\":\"CONFIRMED\"}").header("Authorization", token))
                .andExpect(status().isConflict());

        // A second request returns the same tombstone. An evaluation ignores the erased row.
        mvc.perform(json(post(erase), "{\"reason\":\"Again\"}").header("Authorization", token)).andExpect(jsonPath("$.tombstoneHash", is(tombstone)));
        mvc.perform(post(evaluate).header("Authorization", token)).andExpect(jsonPath("$.evaluated_count", is(0)));

        jdbc.update("update submissions set erasure_reason = 'Other' where id = ?", erased.getId());
        mvc.perform(get(verify).header("Authorization", token)).andExpect(jsonPath("$.tamperDetected", is(true)));
    }

    @Test
    void certificateHoldsNoLevelBeforeAnEvaluation() throws Exception {
        Submission sub = submit(newAssignment(), "Mei Lin", TEXT);
        mvc.perform(get("/api/classrooms/assignments/{a}/submissions/{id}/certificate", sub.getAssignmentId(), sub.getId()).header("Authorization", bearer("faculty")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ugc_classification", nullValue()))
                .andExpect(jsonPath("$.peer_similarity_score", nullValue()))
                .andExpect(jsonPath("$.merkle_root", is(sub.getLedgerHash())))
                .andExpect(jsonPath("$.integrity_verification.isCryptographicallyValid", is(true)));
        mvc.perform(get("/api/classrooms/assignments/999/submissions/{id}/certificate", sub.getId()).header("Authorization", bearer("faculty"))).andExpect(status().isNotFound());
    }

    @Test
    void ugcLevelOfClassroomWorkIsIndicativeOnly() throws Exception {
        Assignment assignment = newAssignment();
        Submission sub = submit(assignment, "Mei Lin", TEXT);
        submit(assignment, "Other Student", TEXT);
        mvc.perform(post("/api/classrooms/assignments/{id}/evaluate", assignment.getId()).header("Authorization", bearer("faculty")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.evaluated_submissions[*].penaltyReason", everyItem(not(matchesPattern("(?is).*(ugc|debar|cancel|registration).*")))));
        mvc.perform(get("/api/classrooms/assignments/{a}/submissions/{id}/certificate", assignment.getId(), sub.getId()).header("Authorization", bearer("faculty")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ugc_classification.level", is("Level 3")))
                .andExpect(jsonPath("$.ugc_classification.regulationApplies", is(false)))
                .andExpect(jsonPath("$.ugc_classification.scopeNote", containsString("institution's own rules")))
                .andExpect(jsonPath("$.ugc_classification.studentPenalty", nullValue()))
                .andExpect(jsonPath("$.ugc_classification.facultyPenalty", nullValue()));
        mvc.perform(json(post("/api/classrooms/ugc2018/evaluate"), "{\"similarityScore\":61}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.level", is("Level 3")))
                .andExpect(jsonPath("$.scopeNote", containsString("theses, dissertations, and publications")))
                .andExpect(jsonPath("$.studentPenalty", is("The student's registration for the programme is cancelled.")));
        mvc.perform(json(post("/api/classrooms/ugc2018/evaluate"), "{}")).andExpect(status().isBadRequest());
    }

    @Test
    void csvExportQuotesCellsAndStopsFormulas() throws Exception {
        Assignment assignment = newAssignment();
        classroomService.submitAssignment(assignment.getId(), "=HYPERLINK(\"http://x\",\"y\")", "a@test.example", "a,b.txt", TEXT, null);
        String csv = mvc.perform(get("/api/classrooms/assignments/{id}/export.csv", assignment.getId()).header("Authorization", bearer("auditor")))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.valueOf("text/csv")))
                .andExpect(header().string("Content-Disposition", containsString("attachment")))
                .andReturn().getResponse().getContentAsString();
        String[] lines = csv.split("\r\n");
        assertEquals(2, lines.length);
        assertTrue(lines[0].startsWith("Submission ID,Student name"));
        assertTrue(lines[1].contains(",\"'=HYPERLINK(\"\"http://x\"\",\"\"y\"\")\",a@test.example,\"a,b.txt\","), lines[1]);
    }

    @Test
    void createEndpointsCheckInput() throws Exception {
        String token = bearer("faculty");
        String body = mvc.perform(json(post("/api/classrooms"), "{\"name\":\"New class\",\"subject\":\"CS\"}").header("Authorization", token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.instructor", is("Real faculty")))
                .andExpect(jsonPath("$.studentCount", is(0))).andExpect(jsonPath("$.meanIntegrityScore", nullValue()))
                .andExpect(jsonPath("$.code", startsWith("VTS-"))).andReturn().getResponse().getContentAsString();
        int id = JsonPath.read(body, "$.id");
        mvc.perform(json(post("/api/classrooms"), "{}").header("Authorization", token)).andExpect(status().isBadRequest());
        mvc.perform(json(post("/api/classrooms/" + id + "/assignments"), "{\"title\":\"T\",\"maxMarks\":\"many\"}").header("Authorization", token))
                .andExpect(status().isBadRequest());
        mvc.perform(json(post("/api/classrooms/999999/assignments"), "{\"title\":\"T\"}").header("Authorization", token)).andExpect(status().isNotFound());
        body = mvc.perform(json(post("/api/classrooms/" + id + "/assignments"), "{\"title\":\"T\",\"maxMarks\":20}").header("Authorization", token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.dueDate", nullValue())).andReturn().getResponse().getContentAsString();
        int assignment = JsonPath.read(body, "$.id");

        String rubrics = "/api/classrooms/assignments/" + assignment + "/rubrics";
        mvc.perform(json(post(rubrics), "{\"id\":1,\"minSimilarity\":80,\"maxSimilarity\":100,\"markPenalty\":5}").header("Authorization", token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.id", not(is(1)))).andExpect(jsonPath("$.assignmentId", is(assignment)));
        mvc.perform(json(post(rubrics), "{\"minSimilarity\":80,\"maxSimilarity\":20}").header("Authorization", token)).andExpect(status().isBadRequest());
        mvc.perform(json(post(rubrics), "{not json").header("Authorization", token)).andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").exists());
    }
}
