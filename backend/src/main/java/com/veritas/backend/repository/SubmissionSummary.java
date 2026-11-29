package com.veritas.backend.repository;

import com.veritas.backend.model.ReviewDecision;
import com.veritas.backend.model.Submission;

import java.time.LocalDateTime;

/** Submission columns without the document text. Use it for lists and statistics. */
public record SubmissionSummary(Long id, Long assignmentId, String studentName, String studentEmail,
                                Double similarityScore, String status, ReviewDecision reviewDecision,
                                LocalDateTime submittedAt, Long topMatchId, String topMatchName,
                                Double topMatchScore, Boolean demo, Long submitterUserId) {

    /** True when an evaluation computed the score. Old pending rows hold a default score of 0. */
    public boolean evaluated() {
        return similarityScore != null && !Submission.PENDING.equals(status);
    }

    public boolean flagged() {
        return Submission.FLAGGED.equals(status);
    }
}
