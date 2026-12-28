package com.veritas.backend.service;

import java.util.List;

/**
 * The similarity level that UGC regulation 8 (2018) describes for a percentage.
 * It is not a finding, and Veritas makes no recommendation. The text follows ai-engine/core/compliance_ugc.py.
 *
 * @param studentPenalty    what regulation 12.1 lists for a thesis or dissertation. Null for classroom work.
 * @param facultyPenalty    what regulation 12.2 lists for a publication. Null for classroom work.
 * @param regulationApplies false for classroom work. Null when the type of document is not known.
 */
public record Ugc2018(String level, double similarityScore, String threshold, String studentPenalty, String facultyPenalty,
                      Boolean regulationApplies, String scopeNote, String decisionNote,
                      List<String> statutoryExclusions, String legalStatute) {

    static final String SCOPE_NOTE = "Indicative only. The UGC 2018 regulations cover theses, dissertations, and publications. "
            + "Regulation 2(o) leaves out assignments, term papers, and course work. For those, the institution's own rules decide.";
    private static final String DECISION_NOTE = "Indicated level only. The decision rests with the panel (DAIP and IAIP).";
    private static final String CLASSROOM_DECISION_NOTE = "Indicated level only. The decision rests with the institution under its own rules.";
    private static final String STATUTE = "UGC (Promotion of Academic Integrity and Prevention of Plagiarism in Higher Educational "
            + "Institutions) Regulations, 2018";

    static final List<String> THRESHOLDS = List.of("Up to 10%", "Above 10% to 40%", "Above 40% to 60%", "Above 60%");

    private static final List<String> THESIS_PENALTIES = List.of(
            "Minor similarities, no penalty.",
            "The student is asked to submit a revised script within a stipulated period of not more than 6 months.",
            "The student is debarred from submitting a revised script for a period of one year.",
            "The student's registration for the programme is cancelled.");

    private static final List<String> PUBLICATION_PENALTIES = List.of(
            "Minor similarities, no penalty.",
            "The author is asked to withdraw the manuscript.",
            "The author is asked to withdraw the manuscript, is denied one annual increment, and may not supervise "
                    + "any new Master's, M.Phil., or Ph.D. student or scholar for two years.",
            "The author is asked to withdraw the manuscript, is denied two successive annual increments, and may not "
                    + "supervise any new Master's, M.Phil., or Ph.D. student or scholar for three years.");

    private static final List<String> EXCLUSIONS = List.of(
            "Regulation 7(i): quoted work with the necessary permission or attribution",
            "Regulation 7(ii): references, bibliography, table of contents, preface, and acknowledgements",
            "Regulation 7(iii): generic terms, laws, standard symbols, and standard equations");

    /** The level number, 0 to 3. */
    public static int level(double similarityScore) {
        return similarityScore <= 10.0 ? 0 : similarityScore <= 40.0 ? 1 : similarityScore <= 60.0 ? 2 : 3;
    }

    /** Reference text for a percentage, with the penalties that regulation 12 lists. */
    public static Ugc2018 reference(Double similarityScore) {
        if (similarityScore == null || !(similarityScore >= 0 && similarityScore <= 100)) {
            throw new IllegalArgumentException("similarityScore must be a number from 0 to 100.");
        }
        int level = level(similarityScore);
        return new Ugc2018("Level " + level, similarityScore, THRESHOLDS.get(level), THESIS_PENALTIES.get(level),
                PUBLICATION_PENALTIES.get(level), null, SCOPE_NOTE, DECISION_NOTE, EXCLUSIONS, STATUTE);
    }

    /** The level of a classroom submission. The regulations do not cover it, so it names no penalty. */
    public static Ugc2018 classroom(double similarityScore) {
        int level = level(similarityScore);
        return new Ugc2018("Level " + level, similarityScore, THRESHOLDS.get(level), null, null, false,
                SCOPE_NOTE, CLASSROOM_DECISION_NOTE, EXCLUSIONS, STATUTE);
    }
}
