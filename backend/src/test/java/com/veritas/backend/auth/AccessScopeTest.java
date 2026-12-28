package com.veritas.backend.auth;

import com.jayway.jsonpath.JsonPath;
import com.veritas.backend.IntegrationTest;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Submission;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.ResultActions;

import java.io.ByteArrayOutputStream;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** What a student and a demo account can do inside their own scope, and the edges of that scope. */
class AccessScopeTest extends IntegrationTest {

    private static final String TEXT = "Raft elects one leader for each term. The leader copies its log. Followers vote once.";

    @Autowired private JdbcTemplate jdbc;

    private ResultActions read(String token, String path) throws Exception {
        return mvc.perform(get(path).header("Authorization", token));
    }

    private ResultActions send(String token, String path, String body) throws Exception {
        return mvc.perform(json(post(path), body).header("Authorization", token));
    }

    private int submitAs(String token, Object assignment, String body) throws Exception {
        return JsonPath.read(send(token, "/api/classrooms/assignments/" + assignment + "/submit", body)
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(), "$.id");
    }

    @Test
    void studentReadsOnlyTheRowsOfTheAccount() throws Exception {
        Assignment assignment = newAssignment();
        String student = bearer("student");
        int own = submitAs(student, assignment.getId(), "{\"rawText\":\"" + TEXT + "\"}");
        // The email of the student on a row that the account did not submit proves nothing.
        Submission spoofed = classroomService.submitAssignment(assignment.getId(), "Classmate Person", "real.student@test.example", "a.txt", TEXT, null);
        String faculty = bearer("faculty");
        send(faculty, "/api/classrooms/assignments/" + assignment.getId() + "/evaluate", "{}").andExpect(jsonPath("$.evaluated_count", is(2)));
        send(faculty, "/api/submissions/" + own + "/reviews", "{\"decision\":\"NEEDS_INFO\",\"note\":\"Compare with Classmate Person\"}").andExpect(status().isOk());

        String list = "/api/classrooms/assignments/" + assignment.getId() + "/submissions";
        read(faculty, list).andExpect(jsonPath("$", hasSize(2))).andExpect(jsonPath("$[0].topMatchName", is("Classmate Person")));
        read(student, list).andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id", contains(own)))
                .andExpect(jsonPath("$[0].studentName", is("Real student")))
                .andExpect(jsonPath("$[0].studentEmail", is("real.student@test.example")))
                .andExpect(jsonPath("$[0].similarityScore", is(100.0)))
                .andExpect(jsonPath("$[0].topMatchId", nullValue())).andExpect(jsonPath("$[0].topMatchName", nullValue()))
                .andExpect(jsonPath("$[0].topMatchScore", nullValue()))
                .andExpect(content().string(not(containsString("ubmitterUserId"))));
        read(student, "/api/submissions/" + own + "/reviews").andExpect(status().isOk())
                .andExpect(jsonPath("$[0].decision", is("NEEDS_INFO"))).andExpect(jsonPath("$[0].note", nullValue()));

        for (String path : List.of("/api/classrooms/submissions/" + own + "/verify", "/api/classrooms/submissions/" + own + "/merkle",
                list + "/" + own + "/certificate", "/api/classrooms/ledger/blocks", "/api/graph/nodes", "/api/graph/collusion-chains")) {
            read(student, path).andExpect(status().isOk()).andExpect(content().string(not(containsString("Classmate"))));
        }
        read(student, "/api/graph/nodes").andExpect(jsonPath("$.edges", empty()));
        read(student, "/api/analytics/overview").andExpect(jsonPath("$.topPairs", empty()));
        mvc.perform(get("/api/analytics/overview")).andExpect(jsonPath("$.topPairs", empty()));
        read(student, "/api/classrooms/submissions/" + spoofed.getId() + "/verify").andExpect(status().isNotFound());
    }

    @Test
    void idsThatDoNotMatchGiveNotFound() throws Exception {
        String student = bearer("student");
        Assignment assignment = newAssignment();
        int own = submitAs(student, assignment.getId(), "{\"rawText\":\"" + TEXT + "\"}");
        Submission other = submit(assignment, "Other Person", TEXT);
        Long wrong = newAssignment().getId();
        for (String token : List.of(student, bearer("faculty"))) {
            read(token, "/api/classrooms/assignments/" + wrong + "/submissions/" + own + "/certificate").andExpect(status().isNotFound());
        }
        read(student, "/api/classrooms/assignments/" + assignment.getId() + "/submissions/" + other.getId() + "/certificate").andExpect(status().isNotFound());
        read(bearer("faculty"), "/api/classrooms/assignments/999999/export.csv").andExpect(status().isNotFound());
    }

    @Test
    void submitRejectsAnExpiredSession() throws Exception {
        String path = "/api/classrooms/assignments/" + newAssignment().getId() + "/submit";
        send("Bearer " + "x".repeat(43), path, "{\"rawText\":\"text\"}").andExpect(status().isUnauthorized());
        send("Bearer " + "x".repeat(43), "/api/auth/demo", "{\"type\":\"student\"}").andExpect(status().isOk());
    }

    @Test
    void demoStudentOwnsTheSeededRow() throws Exception {
        read(demoBearer("student"), "/api/classrooms/assignments/1/submissions").andExpect(status().isOk())
                .andExpect(jsonPath("$[0].studentName", is("Arjun Patel")))
                .andExpect(content().string(not(containsString("Rohan"))));
    }

    @Test
    void demoFacultyWorksInsideDemoDataOnly() throws Exception {
        String demo = demoBearer("faculty");
        int classroom = JsonPath.read(send(demo, "/api/classrooms", "{\"name\":\"Demo made\"}").andExpect(status().isOk())
                .andExpect(jsonPath("$.demo", is(true))).andReturn().getResponse().getContentAsString(), "$.id");
        int assignment = JsonPath.read(send(demo, "/api/classrooms/" + classroom + "/assignments", "{\"title\":\"T\"}")
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(), "$.id");
        String base = "/api/classrooms/assignments/" + assignment;
        send(demo, base + "/rubrics", "{\"minSimilarity\":1,\"maxSimilarity\":2,\"markPenalty\":0}").andExpect(status().isOk());

        ByteArrayOutputStream zip = new ByteArrayOutputStream();
        try (ZipOutputStream out = new ZipOutputStream(zip)) {
            out.putNextEntry(new ZipEntry("visitor_one.txt"));
            out.write(TEXT.getBytes());
        }
        mvc.perform(multipart(base + "/bulk").file(new MockMultipartFile("file", "a.zip", "application/zip", zip.toByteArray()))
                .header("Authorization", demo)).andExpect(status().isOk()).andExpect(jsonPath("$.created[0].demo", is(true)));
        int second = submitAs(demoBearer("student"), assignment, "{\"studentName\":\"Visitor Two\",\"rawText\":\"" + TEXT + "\"}");

        // A real person can submit to a demo classroom. Demo staff must not see or score that row.
        int real = submitAs(bearer("student"), assignment, "{\"studentName\":\"Secret Person\",\"rawText\":\"" + TEXT + "\"}");
        send(bearer("faculty"), base + "/evaluate", "{}").andExpect(jsonPath("$.evaluated_count", is(3)));
        jdbc.update("update submissions set top_match_id = ?, top_match_name = 'Secret Person' where id = ?", real, second);
        for (String path : List.of(base + "/submissions", base + "/export.csv", "/api/classrooms/ledger/blocks", "/api/graph/nodes",
                "/api/graph/collusion-chains", "/api/analytics/overview")) {
            read(demo, path).andExpect(status().isOk()).andExpect(content().string(not(containsString("Secret"))));
        }
        send(demo, base + "/evaluate", "{}").andExpect(status().isOk()).andExpect(jsonPath("$.evaluated_count", is(2)))
                .andExpect(content().string(not(containsString("Secret"))));
        read(demo, "/api/analytics/overview").andExpect(jsonPath("$.topPairs", not(empty())));

        send(demo, "/api/submissions/" + second + "/reviews", "{\"decision\":\"CONFIRMED\"}").andExpect(status().isOk());
        send(demo, "/api/submissions/" + second + "/erase", "{}").andExpect(status().isOk());
        send(demo, "/api/submissions/" + real + "/erase", "{}").andExpect(status().isForbidden())
                .andExpect(jsonPath("$.detail", is("A demo account can change demo data only.")));
        assertEquals(1, jdbc.queryForObject("select count(*) from submissions where id = ? and raw_text is not null", Integer.class, real));
    }

    @Test
    void marksFollowTheLatestReview() throws Exception {
        String faculty = bearer("faculty");
        Assignment created = newAssignment();
        jdbc.update("update assignments set max_marks = 33.3 where id = ?", created.getId());
        String text = TEXT.repeat(5); // A short text is weak evidence and costs no marks.
        Submission row = submit(created, "First Student", text);
        submit(created, "Second Student", text);
        String list = "/api/classrooms/assignments/" + created.getId() + "/submissions";
        String reviews = "/api/submissions/" + row.getId() + "/reviews";
        String evaluate = "/api/classrooms/assignments/" + created.getId() + "/evaluate";

        // A review before the evaluation changes no marks.
        send(faculty, reviews, "{\"decision\":\"DISMISSED\"}").andExpect(status().isOk());
        read(faculty, list).andExpect(jsonPath("$[0].finalMarks", nullValue())).andExpect(jsonPath("$[0].ledgerHash", is(row.getLedgerHash())));
        send(faculty, evaluate, "{}").andExpect(status().isOk());
        String dismissed = check(list, row, 33.3, 0.0, "A reviewer dismissed the flag");

        send(faculty, reviews, "{\"decision\":\"CONFIRMED\"}").andExpect(status().isOk());
        String confirmed = check(list, row, 0.0, 33.3, "provisional");
        assertNotEquals(dismissed, confirmed, "The seal covers the marks");
        send(faculty, reviews, "{\"decision\":\"NEEDS_INFO\"}").andExpect(status().isOk());
        assertEquals(confirmed, check(list, row, 0.0, 33.3, "provisional"), "No new seal without a change of the marks");

        send(faculty, reviews, "{\"decision\":\"DISMISSED\"}").andExpect(status().isOk());
        check(list, row, 33.3, 0.0, "A reviewer dismissed the flag");
        send(faculty, evaluate, "{}").andExpect(status().isOk());
        check(list, row, 33.3, 0.0, "A reviewer dismissed the flag");
        send(faculty, reviews, "{\"decision\":\"NEEDS_INFO\"}").andExpect(status().isOk());
        check(list, row, 0.0, 33.3, "provisional");

        // A row of an older version has no stored rubric result.
        jdbc.update("update submissions set evaluated_marks = null, evaluated_deductions = null, evaluated_reason = null, rubric_deductions = null where id = ?", row.getId());
        send(faculty, reviews, "{\"decision\":\"DISMISSED\"}").andExpect(status().isOk());
        check(list, row, 33.3, 0.0, "A reviewer dismissed the flag");
        send(faculty, reviews, "{\"decision\":\"CONFIRMED\"}").andExpect(status().isOk());
        check(list, row, 0.0, 33.3, "provisional");

        // A new seal would hide the change of the text.
        jdbc.update("update submissions set raw_text = 'changed' where id = ?", row.getId());
        send(faculty, reviews, "{\"decision\":\"DISMISSED\"}").andExpect(status().isConflict());
        read(faculty, list).andExpect(jsonPath("$[0].reviewDecision", is("CONFIRMED"))).andExpect(jsonPath("$[0].finalMarks", is(0.0)));
        read(faculty, "/api/classrooms/submissions/" + row.getId() + "/verify").andExpect(jsonPath("$.tamperDetected", is(true)));
    }

    /** Returns the ledger hash. */
    private String check(String list, Submission row, double marks, double deductions, String reason) throws Exception {
        String body = read(bearer("faculty"), list)
                .andExpect(jsonPath("$[0].finalMarks", is(marks))).andExpect(jsonPath("$[0].finalGrade", is(marks)))
                .andExpect(jsonPath("$[0].rubricDeductions", is(deductions)))
                .andExpect(jsonPath("$[0].penaltyReason", containsString(reason)))
                .andExpect(jsonPath("$[0].status", is(Submission.FLAGGED))).andReturn().getResponse().getContentAsString();
        read(bearer("faculty"), "/api/classrooms/submissions/" + row.getId() + "/verify").andExpect(jsonPath("$.integrityStatus", is("VALID")));
        return JsonPath.read(body, "$[0].ledgerHash");
    }
}
