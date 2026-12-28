package com.veritas.backend.model;

import com.fasterxml.jackson.annotation.JsonIgnore;
import jakarta.persistence.*;
import java.time.Instant;

/** One human review of one submission. Reviews are append-only. */
@Entity
@Table(name = "submission_reviews")
public class SubmissionReview {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @JsonIgnore
    @Column(nullable = false)
    private Long submissionId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private ReviewDecision decision;

    @Column(length = 2000)
    private String note;

    @JsonIgnore
    private Long reviewerId;

    private String reviewerName;

    @Column(nullable = false)
    private Instant createdAt;

    public SubmissionReview() {}

    public SubmissionReview(Long submissionId, ReviewDecision decision, String note, User reviewer) {
        this.submissionId = submissionId;
        this.decision = decision;
        this.note = note;
        this.reviewerId = reviewer.getId();
        this.reviewerName = reviewer.getName();
        this.createdAt = Instant.now();
    }

    public Long getId() { return id; }
    public Long getSubmissionId() { return submissionId; }
    public ReviewDecision getDecision() { return decision; }
    public String getNote() { return note; }
    public Long getReviewerId() { return reviewerId; }
    public String getReviewerName() { return reviewerName; }
    public Instant getCreatedAt() { return createdAt; }
}
