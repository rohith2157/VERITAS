package com.veritas.backend.controller;

import com.veritas.backend.IntegrationTest;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;

import static org.hamcrest.Matchers.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

public class ClassroomControllerTest extends IntegrationTest {

    @Test
    public void testGetAllClassroomsReturnsSeededCourse() throws Exception {
        mvc.perform(get("/api/classrooms"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", not(empty())))
                .andExpect(jsonPath("$[0].name", containsString("CS 401")))
                .andExpect(jsonPath("$[0].demo", is(true)))
                .andExpect(jsonPath("$[0].studentCount", is(5)))
                .andExpect(jsonPath("$[0].activeAssignmentsCount", is(1)));
    }

    @Test
    public void testGetAssignmentsAndSubmissionsContract() throws Exception {
        // 1. Verify assignments list
        mvc.perform(get("/api/classrooms/1/assignments"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", not(empty())))
                .andExpect(jsonPath("$[0].title", containsString("Assignment 3")));

        // 2. Verify assignment details
        mvc.perform(get("/api/classrooms/assignments/1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.assignment.id", is(1)))
                .andExpect(jsonPath("$.rubrics", not(empty())))
                .andExpect(jsonPath("$.submissions_count", greaterThanOrEqualTo(5)));

        // 3. Verify submissions list contains the 5 seeded students
        mvc.perform(get("/api/classrooms/assignments/1/submissions").header("Authorization", bearer("faculty")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(greaterThanOrEqualTo(5))))
                .andExpect(jsonPath("$[*].studentName", hasItems("Arjun Patel", "Rohan Gupta", "Elena Rostova", "David Chen", "Sarah Jenkins")));
    }

    @Test
    public void testLedgerBlocksAndVerificationEndpoints() throws Exception {
        // 1. Verify ledger blocks
        mvc.perform(get("/api/classrooms/ledger/blocks").header("Authorization", bearer("faculty")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(greaterThanOrEqualTo(5))))
                .andExpect(jsonPath("$[0].height", greaterThanOrEqualTo(5)))
                .andExpect(jsonPath("$[*].validator", everyItem(containsString("single instance"))));

        // 2. Verify submission SHA-256 seal
        mvc.perform(get("/api/classrooms/submissions/1/ledger").header("Authorization", bearer("faculty")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.isCryptographicallyValid", is(true)))
                .andExpect(jsonPath("$.tamperDetected", is(false)));
    }

    @Test
    public void testStudioHealthAndComparisonEndpoints() throws Exception {
        // 1. Health check
        mvc.perform(get("/api/studio/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("UP")))
                .andExpect(jsonPath("$.gateway", containsString("Veritas")));

        // 2. 1-to-1 comparison gateway
        String jsonPayload = """
                {
                    "text_a": "Distributed consensus algorithms ensure node clusters reach agreement.",
                    "text_b": "Distributed consensus algorithms ensure node clusters reach agreement.",
                    "title_a": "Doc A",
                    "title_b": "Doc B"
                }
                """;

        mvc.perform(post("/api/studio/compare-1to1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(jsonPayload))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("success")))
                .andExpect(jsonPath("$.similarity_percentage", is(100.0)))
                .andExpect(jsonPath("$.degraded", is(true)))
                .andExpect(jsonPath("$.degradedReason", containsString("not reachable")));

        // 3. AI forensics has no fallback
        mvc.perform(post("/api/studio/ai-forensics").contentType(MediaType.APPLICATION_JSON).content("{\"text\":\"Some text\"}"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.detail", containsString("not reachable")));
    }
}
