package com.veritas.backend.service;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/** The expected text comes from regulations 7, 8, and 12. See ai-engine/core/compliance_ugc.py. */
class Ugc2018Test {

    @Test
    void levelsFollowRegulation8() {
        double[] scores = {0, 10, 10.004, 40, 40.01, 60, 60.01, 100};
        int[] levels = {0, 0, 1, 1, 2, 2, 3, 3};
        for (int i = 0; i < scores.length; i++) {
            assertEquals("Level " + levels[i], Ugc2018.reference(scores[i]).level(), "score " + scores[i]);
        }
        assertThrows(IllegalArgumentException.class, () -> Ugc2018.reference(null));
        assertThrows(IllegalArgumentException.class, () -> Ugc2018.reference(101.0));
        assertThrows(IllegalArgumentException.class, () -> Ugc2018.reference(Double.NaN));
    }

    @Test
    void penaltiesFollowRegulation12() {
        assertEquals("Minor similarities, no penalty.", Ugc2018.reference(7.5).studentPenalty());
        assertTrue(Ugc2018.reference(25.0).studentPenalty().contains("not more than 6 months"));
        assertTrue(Ugc2018.reference(25.0).facultyPenalty().contains("withdraw the manuscript"));
        assertTrue(Ugc2018.reference(52.0).studentPenalty().contains("period of one year"));
        assertTrue(Ugc2018.reference(52.0).facultyPenalty().contains("denied one annual increment"));
        assertTrue(Ugc2018.reference(84.0).studentPenalty().endsWith("registration for the programme is cancelled."));
        assertTrue(Ugc2018.reference(84.0).facultyPenalty().contains("two successive annual increments"));
    }

    @Test
    void exclusionsFollowRegulation7() {
        assertEquals(3, Ugc2018.reference(5.0).statutoryExclusions().size());
        assertTrue(Ugc2018.reference(5.0).statutoryExclusions().get(2).startsWith("Regulation 7(iii)"));
    }

    @Test
    void classroomWorkNamesNoPenalty() {
        Ugc2018 result = Ugc2018.classroom(84.0);
        assertEquals(false, result.regulationApplies());
        assertNull(result.studentPenalty());
        assertNull(result.facultyPenalty());
        assertTrue(result.scopeNote().contains("Regulation 2(o)"));
        assertFalse(result.decisionNote().contains("DAIP"));
    }
}
