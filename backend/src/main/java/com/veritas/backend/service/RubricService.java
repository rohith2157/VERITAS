package com.veritas.backend.service;

import com.veritas.backend.model.RubricRule;
import com.veritas.backend.model.Submission;
import org.springframework.stereotype.Service;

import java.util.Comparator;
import java.util.List;
import java.util.Locale;

@Service
public class RubricService {

    public static class GradingResult {
        private final Double finalMarks;
        private final Double deductedMarks;
        private final String penaltyReason;
        private final String status;

        public GradingResult(Double finalMarks, Double deductedMarks, String penaltyReason, String status) {
            this.finalMarks = finalMarks;
            this.deductedMarks = deductedMarks;
            this.penaltyReason = penaltyReason;
            this.status = status;
        }

        public Double getFinalMarks() { return finalMarks; }
        public Double getDeductedMarks() { return deductedMarks; }
        public String getPenaltyReason() { return penaltyReason; }
        public String getStatus() { return status; }
    }

    /**
     * Applies the teacher's rubric to a similarity percentage.
     * A band includes its lower edge. The next band owns the upper edge, so 15.0 belongs to 15-40, not 0-15.
     * When bands overlap, the band with the highest lower edge applies. For equal edges the newest rule applies.
     */
    public GradingResult evaluate(Double similarityScore, Double maxMarks, List<RubricRule> rules) {
        double max = maxMarks == null ? 100.0 : maxMarks;
        double score = similarityScore == null ? 0.0 : similarityScore;

        RubricRule rule = rules == null ? null : rules.stream()
                .filter(r -> score >= r.getMinSimilarity() && score <= r.getMaxSimilarity())
                .max(Comparator.comparing(RubricRule::getMinSimilarity)
                        .thenComparing(RubricRule::getId, Comparator.nullsFirst(Comparator.naturalOrder())))
                .orElse(null);

        if (rule == null) {
            return new GradingResult(max, 0.0, format("Similarity of %.1f%% matches no rubric band. No deduction.", score), Submission.EVALUATED);
        }
        if (Boolean.TRUE.equals(rule.getIsZeroFail())) {
            return new GradingResult(0.0, max,
                    format("Similarity of %.1f%% reached the review threshold. The mark of 0 is provisional until a person reviews the evidence.", score),
                    Submission.FLAGGED);
        }
        double deducted = Math.min(max, rule.getDeductionPoints());
        return new GradingResult(max - deducted, deducted,
                format("Similarity of %.1f%% is in rubric band: %s (%.1f marks deducted)", score, rule.getCriterion(), deducted),
                Submission.EVALUATED);
    }

    /** The standard bands. Deductions scale with the maximum marks of the assignment. */
    public List<RubricRule> defaultRules(Long assignmentId, double maxMarks) {
        double moderate = maxMarks * 0.15;
        double high = maxMarks * 0.25;
        return List.of(
                new RubricRule(assignmentId, 0.0, 15.0, 0.0, false, "Below 15% similarity: no deduction"),
                new RubricRule(assignmentId, 15.0, 40.0, moderate, false, format("15%% to 40%% similarity: %.1f marks deducted", moderate)),
                new RubricRule(assignmentId, 40.0, 60.0, high, false, format("40%% to 60%% similarity: %.1f marks deducted", high)),
                new RubricRule(assignmentId, 60.0, 100.0, maxMarks, true, "60% similarity or more: flagged for human review")
        );
    }

    private static String format(String pattern, Object... args) {
        return String.format(Locale.ROOT, pattern, args);
    }
}
