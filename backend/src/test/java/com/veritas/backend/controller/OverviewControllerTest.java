package com.veritas.backend.controller;

import com.jayway.jsonpath.JsonPath;
import com.jayway.jsonpath.ReadContext;
import com.veritas.backend.IntegrationTest;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Submission;
import org.junit.jupiter.api.Test;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class OverviewControllerTest extends IntegrationTest {

    private ReadContext overview() throws Exception {
        return JsonPath.parse(mvc.perform(get("/api/analytics/overview").header("Authorization", bearer("faculty"))).andExpect(status().isOk()).andReturn().getResponse().getContentAsString());
    }

    @Test
    void overviewCountsStoredSubmissions() throws Exception {
        ReadContext before = overview();
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "Pair One", "quokka wombat numbat bilby");
        submit(assignment, "Pair Two", "quokka wombat numbat bilby");
        submit(assignment, "Other", "completely different words written here");

        ReadContext pending = overview();
        assertEquals((int) before.read("$.totals.pending") + 3, (int) pending.read("$.totals.pending"));
        Map<String, Object> stats = ((List<Map<String, Object>>) pending.read("$.byAssignment[?(@.assignmentId==" + assignment.getId() + ")]")).getFirst();
        assertNull(stats.get("meanSimilarity"));
        assertEquals(3, stats.get("submissions"));

        String token = bearer("faculty");
        mvc.perform(post("/api/classrooms/assignments/{id}/evaluate", assignment.getId()).header("Authorization", token)).andExpect(status().isOk());
        ReadContext after = overview();
        for (String key : List.of("submissions", "evaluated")) {
            assertEquals((int) before.read("$.totals." + key) + 3, (int) after.read("$.totals." + key), key);
        }
        assertEquals((int) before.read("$.totals.flagged") + 2, (int) after.read("$.totals.flagged"));
        assertEquals((int) before.read("$.totals.awaitingReview") + 2, (int) after.read("$.totals.awaitingReview"));
        assertEquals((int) before.read("$.ugcDistribution[3].count") + 2, (int) after.read("$.ugcDistribution[3].count"));
        assertEquals((int) before.read("$.histogram[9].count") + 2, (int) after.read("$.histogram[9].count"));
        assertEquals(10, (int) after.read("$.histogram.length()"));
        assertEquals(100, (int) after.read("$.histogram[9].to"));
        stats = ((List<Map<String, Object>>) after.read("$.byAssignment[?(@.assignmentId==" + assignment.getId() + ")]")).getFirst();
        assertEquals(66.67, stats.get("meanSimilarity"));
        assertEquals(LocalDate.now().toString(), after.read("$.recent[13].date"));
        assertEquals((int) before.read("$.recent[13].count") + 3, (int) after.read("$.recent[13].count"));
        assertFalse(((List<?>) after.read("$.topPairs")).isEmpty());
        assertEquals(100.0, (double) after.read("$.topPairs[0].score"));

        mvc.perform(json(post("/api/submissions/{id}/reviews", a.getId()), "{\"decision\":\"CONFIRMED\"}").header("Authorization", token)).andExpect(status().isOk());
        ReadContext reviewed = overview();
        assertEquals((int) after.read("$.totals.awaitingReview") - 1, (int) reviewed.read("$.totals.awaitingReview"));
        assertEquals((int) after.read("$.reviewDecisions.CONFIRMED") + 1, (int) reviewed.read("$.reviewDecisions.CONFIRMED"));
    }

    @Test
    void graphComesFromEvaluatedSubmissions() throws Exception {
        Assignment assignment = newAssignment();
        Submission a = submit(assignment, "Graph One", "quokka wombat numbat bilby");
        Submission b = submit(assignment, "Graph Two", "quokka wombat numbat bilby");
        String nodeA = "submission-" + a.getId();
        mvc.perform(get("/api/graph/nodes").header("Authorization", bearer("faculty"))).andExpect(status().isOk())
                .andExpect(jsonPath("$.nodes[*].node_id", not(hasItem(nodeA))));

        mvc.perform(post("/api/classrooms/assignments/{id}/evaluate", assignment.getId()).header("Authorization", bearer("faculty"))).andExpect(status().isOk());
        String edge = "$.edges[?(@.source_node=='" + nodeA + "')]";
        mvc.perform(get("/api/graph/nodes").header("Authorization", bearer("faculty"))).andExpect(status().isOk())
                .andExpect(jsonPath("$.nodes[*].node_id", hasItem(nodeA)))
                .andExpect(jsonPath(edge, hasSize(1)))
                .andExpect(jsonPath(edge + ".target_node", contains("submission-" + b.getId())))
                .andExpect(jsonPath(edge + ".weight", contains(100.0)))
                .andExpect(content().string(not(containsString("trust_score"))));
        mvc.perform(get("/api/graph/collusion-chains").header("Authorization", bearer("faculty"))).andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.patient_zero_node=='" + nodeA + "')].copy_name", contains("Graph Two")));
    }

    @Test
    void systemStatusShowsTheRealState() throws Exception {
        mvc.perform(get("/api/system/status")).andExpect(status().isOk())
                .andExpect(jsonPath("$.gateway", is("UP")))
                .andExpect(jsonPath("$.aiEngine", is("DOWN")))
                .andExpect(jsonPath("$.database.status", is("UP")))
                .andExpect(jsonPath("$.database.engine", is("H2")))
                .andExpect(jsonPath("$.demoEnabled", is(true)));
    }
}
