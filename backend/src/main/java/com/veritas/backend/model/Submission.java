package com.veritas.backend.model;

import com.fasterxml.jackson.annotation.JsonIgnore;
import jakarta.persistence.*;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;

@Entity
@Table(name = "submissions")
public class Submission {

    public static final String PENDING = "PENDING";
    public static final String EVALUATED = "EVALUATED";
    public static final String FLAGGED = "FLAGGED_FOR_REVIEW";
    public static final String ERASED = "ERASED";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long assignmentId;

    @Column(nullable = false)
    private String studentName;

    private String studentEmail;

    private String filename;

    @Column(columnDefinition = "TEXT")
    private String rawText;

    /** Null until an evaluation computes it. */
    private Double similarityScore;

    /** Null until an evaluation computes it. */
    private Double finalMarks;

    private Double rubricDeductions;

    // The rubric result of the last evaluation. A review can replace the visible marks, and later restore these.
    private Double evaluatedMarks;

    private Double evaluatedDeductions;

    private String evaluatedReason;

    /** The account that submitted the row. Null for anonymous, bulk, and old rows. */
    private Long submitterUserId;

    private String penaltyReason;

    private String status = PENDING;

    private LocalDateTime submittedAt;

    @Column(columnDefinition = "TEXT")
    private String auditReportJson;

    @Column(columnDefinition = "TEXT")
    private String matchedSourcesJson;

    private String ledgerHash;

    /** Null for a seal from an older version. See AuditLedgerService. */
    private Integer sealVersion;

    private Long topMatchId;

    private String topMatchName;

    private Double topMatchScore;

    @Enumerated(EnumType.STRING)
    @Column(length = 20)
    private ReviewDecision reviewDecision;

    // Wrapper types: old rows hold null after ddl-auto=update adds these columns.
    private Boolean demo;

    private Boolean erased;

    private LocalDateTime erasedAt;

    @Column(length = 500)
    private String erasureReason;

    public Submission() {}

    public Submission(Long assignmentId, String studentName, String studentEmail, String filename, String rawText) {
        this.assignmentId = assignmentId;
        this.studentName = studentName;
        this.studentEmail = studentEmail;
        this.filename = filename;
        this.rawText = rawText;
        setSubmittedAt(LocalDateTime.now());
    }

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }

    public Long getAssignmentId() { return assignmentId; }
    public void setAssignmentId(Long assignmentId) { this.assignmentId = assignmentId; }

    public String getStudentName() { return studentName; }
    public void setStudentName(String studentName) { this.studentName = studentName; }

    public String getStudentEmail() { return studentEmail; }
    public void setStudentEmail(String studentEmail) { this.studentEmail = studentEmail; }

    public String getFilename() { return filename; }
    public void setFilename(String filename) { this.filename = filename; }

    public String getRawText() { return rawText; }
    public void setRawText(String rawText) { this.rawText = rawText; }

    public Double getSimilarityScore() { return similarityScore; }
    public void setSimilarityScore(Double similarityScore) { this.similarityScore = similarityScore; }

    public Double getFinalMarks() { return finalMarks; }
    public void setFinalMarks(Double finalMarks) { this.finalMarks = finalMarks; }

    public String getPenaltyReason() { return penaltyReason; }
    public void setPenaltyReason(String penaltyReason) { this.penaltyReason = penaltyReason; }

    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }

    public LocalDateTime getSubmittedAt() { return submittedAt; }

    /** Databases keep microseconds. The ledger seal covers this value, so nanoseconds must not enter it. */
    public void setSubmittedAt(LocalDateTime submittedAt) {
        this.submittedAt = submittedAt == null ? null : submittedAt.truncatedTo(ChronoUnit.MICROS);
    }

    public String getAuditReportJson() { return auditReportJson; }
    public void setAuditReportJson(String auditReportJson) { this.auditReportJson = auditReportJson; }

    public String getMatchedSourcesJson() { return matchedSourcesJson; }
    public void setMatchedSourcesJson(String matchedSourcesJson) { this.matchedSourcesJson = matchedSourcesJson; }

    public String getLedgerHash() { return ledgerHash; }
    public void setLedgerHash(String ledgerHash) { this.ledgerHash = ledgerHash; }

    @JsonIgnore
    public Integer getSealVersion() { return sealVersion; }
    public void setSealVersion(Integer sealVersion) { this.sealVersion = sealVersion; }

    @JsonIgnore
    public Long getSubmitterUserId() { return submitterUserId; }
    public void setSubmitterUserId(Long submitterUserId) { this.submitterUserId = submitterUserId; }

    /** Stores and shows the result of the rubric. Use null marks for a submission without a score. */
    public void setEvaluatedResult(Double marks, Double deductions, String reason) {
        this.evaluatedMarks = marks;
        this.evaluatedDeductions = deductions;
        this.evaluatedReason = reason;
        this.finalMarks = marks;
        this.rubricDeductions = deductions;
        this.penaltyReason = reason;
    }

    /**
     * Sets the visible marks from the rubric result and the latest review decision.
     * A dismissed flag costs no marks. Every other decision shows the rubric result.
     */
    public void applyReviewDecision(double maxMarks) {
        if (finalMarks == null) return; // The submission has no score yet.
        if (evaluatedMarks == null) {
            // An older version stored this row. Its visible marks are the rubric result.
            evaluatedMarks = finalMarks;
            evaluatedDeductions = rubricDeductions != null ? rubricDeductions : Double.valueOf(Math.max(0.0, maxMarks - finalMarks));
            evaluatedReason = penaltyReason;
        }
        boolean dismissed = reviewDecision == ReviewDecision.DISMISSED;
        finalMarks = dismissed ? Double.valueOf(maxMarks) : evaluatedMarks;
        rubricDeductions = dismissed ? Double.valueOf(0.0) : evaluatedDeductions;
        penaltyReason = dismissed ? "A reviewer dismissed the flag. No marks deducted." : evaluatedReason;
    }

    public Long getTopMatchId() { return topMatchId; }
    public void setTopMatchId(Long topMatchId) { this.topMatchId = topMatchId; }

    public String getTopMatchName() { return topMatchName; }
    public void setTopMatchName(String topMatchName) { this.topMatchName = topMatchName; }

    public Double getTopMatchScore() { return topMatchScore; }
    public void setTopMatchScore(Double topMatchScore) { this.topMatchScore = topMatchScore; }

    public ReviewDecision getReviewDecision() { return reviewDecision; }
    public void setReviewDecision(ReviewDecision reviewDecision) { this.reviewDecision = reviewDecision; }

    public boolean isDemo() { return Boolean.TRUE.equals(demo); }
    public void setDemo(boolean demo) { this.demo = demo; }

    public boolean isErased() { return Boolean.TRUE.equals(erased); }
    public void setErased(boolean erased) { this.erased = erased; }

    public LocalDateTime getErasedAt() { return erasedAt; }
    public void setErasedAt(LocalDateTime erasedAt) {
        this.erasedAt = erasedAt == null ? null : erasedAt.truncatedTo(ChronoUnit.MICROS);
    }

    @JsonIgnore
    public String getErasureReason() { return erasureReason; }
    public void setErasureReason(String erasureReason) { this.erasureReason = erasureReason; }

    // Frontend-compatible serialization aliases
    public Double getFinalGrade() { return finalMarks; }

    /** Null until an evaluation runs. Rows from older versions have no stored deduction. */
    public Double getRubricDeductions() {
        if (rubricDeductions != null) return rubricDeductions;
        return finalMarks != null ? Math.max(0.0, 100.0 - finalMarks) : null;
    }
    public void setRubricDeductions(Double rubricDeductions) { this.rubricDeductions = rubricDeductions; }

    public String getEvaluationStatus() { return FLAGGED.equals(status) ? "FLAGGED" : status; }
    public String getFlagReason() { return penaltyReason; }
}
