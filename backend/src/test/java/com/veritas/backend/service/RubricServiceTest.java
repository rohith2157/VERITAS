package com.veritas.backend.service;

import com.veritas.backend.model.RubricRule;
import org.junit.jupiter.api.Test;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

public class RubricServiceTest {

    private final RubricService rubricService = new RubricService();

    @Test
    public void testCleanOriginalityGetsFullMarks() {
        List<RubricRule> rules = List.of(
                new RubricRule(1L, 15.0, 30.0, 15.0, false, "Moderate similarity"),
                new RubricRule(1L, 30.0, 100.0, 100.0, true, "Critical plagiarism")
        );

        RubricService.GradingResult res = rubricService.evaluate(8.5, 100.0, rules);
        assertEquals(100.0, res.getFinalMarks());
        assertEquals(0.0, res.getDeductedMarks());
        assertEquals("EVALUATED", res.getStatus());
    }

    @Test
    public void testModerateSimilarityDeductsPenalty() {
        List<RubricRule> rules = List.of(
                new RubricRule(1L, 15.0, 30.0, 15.0, false, "Moderate similarity"),
                new RubricRule(1L, 30.0, 100.0, 100.0, true, "Critical plagiarism")
        );

        RubricService.GradingResult res = rubricService.evaluate(22.0, 100.0, rules);
        assertEquals(85.0, res.getFinalMarks());
        assertEquals(15.0, res.getDeductedMarks());
        assertEquals("EVALUATED", res.getStatus());
    }

    @Test
    public void testCriticalSimilarityFailsAndFlags() {
        List<RubricRule> rules = List.of(
                new RubricRule(1L, 15.0, 30.0, 15.0, false, "Moderate similarity"),
                new RubricRule(1L, 30.0, 100.0, 100.0, true, "Critical plagiarism")
        );

        RubricService.GradingResult res = rubricService.evaluate(68.4, 100.0, rules);
        assertEquals(0.0, res.getFinalMarks());
        assertEquals(100.0, res.getDeductedMarks());
        assertEquals("FLAGGED_FOR_REVIEW", res.getStatus());
    }

    @Test
    public void testDefaultBandsHaveNoGapAndNoSharedEdge() {
        List<RubricRule> rules = new java.util.ArrayList<>(rubricService.defaultRules(1L, 100.0));
        java.util.Collections.reverse(rules); // The order must not matter.
        double[][] expected = {{0, 100}, {14.99, 100}, {15, 85}, {39.99, 85}, {40, 75}, {59.99, 75}, {60, 0}, {100, 0}};
        for (double[] e : expected) {
            assertEquals(e[1], rubricService.evaluate(e[0], 100.0, rules).getFinalMarks(), "score " + e[0]);
        }
        assertEquals("EVALUATED", rubricService.evaluate(59.99, 100.0, rules).getStatus());
        assertEquals("FLAGGED_FOR_REVIEW", rubricService.evaluate(60.0, 100.0, rules).getStatus());
    }

    @Test
    public void testDefaultDeductionsScaleWithMaxMarks() {
        assertEquals(17.0, rubricService.evaluate(20.0, 20.0, rubricService.defaultRules(1L, 20.0)).getFinalMarks());
    }
}
