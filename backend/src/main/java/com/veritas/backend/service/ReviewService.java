package com.veritas.backend.service;

import com.veritas.backend.model.ReviewDecision;
import com.veritas.backend.model.Submission;
import com.veritas.backend.model.SubmissionReview;
import com.veritas.backend.model.User;
import com.veritas.backend.repository.AssignmentRepository;
import com.veritas.backend.repository.SubmissionRepository;
import com.veritas.backend.repository.SubmissionReviewRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Locale;
import java.util.NoSuchElementException;
import java.util.Objects;

/** Human decisions about submissions: reviews and erasure requests. */
@Service
public class ReviewService {

    public static final String ERASED_NAME = "Erased student";

    private static final Logger log = LoggerFactory.getLogger(ReviewService.class);

    private final SubmissionRepository submissions;
    private final SubmissionReviewRepository reviews;
    private final AssignmentRepository assignments;
    private final AuditLedgerService ledger;

    public ReviewService(SubmissionRepository submissions, SubmissionReviewRepository reviews,
                         AssignmentRepository assignments, AuditLedgerService ledger) {
        this.submissions = submissions;
        this.reviews = reviews;
        this.assignments = assignments;
        this.ledger = ledger;
    }

    @Transactional
    public SubmissionReview review(Long submissionId, String decision, String note, User reviewer) {
        ReviewDecision parsed = parse(decision);
        String cleanNote = note == null || note.isBlank() ? null : note.trim();
        if (cleanNote != null && cleanNote.length() > 2000) {
            throw new IllegalArgumentException("note can have at most 2000 characters.");
        }
        Submission submission = lock(submissionId);
        if (submission.isErased()) throw new IllegalStateException("This submission is erased. There is no evidence to review.");
        boolean mayReseal = ledger.mayReseal(submission);
        Double marksBefore = submission.getFinalMarks();
        submission.setReviewDecision(parsed);
        submission.applyReviewDecision(assignments.findById(submission.getAssignmentId()).orElseThrow().maxMarksOrDefault());
        // The seal covers the marks. It does not cover the decision or the reason.
        if (!Objects.equals(marksBefore, submission.getFinalMarks())) {
            if (!mayReseal) {
                throw new IllegalStateException("The record does not match its ledger seal. The marks cannot change until someone checks the record.");
            }
            ledger.sealSubmission(submission);
        }
        submissions.save(submission);
        return reviews.save(new SubmissionReview(submissionId, parsed, cleanNote, reviewer));
    }

    public List<SubmissionReview> reviewsOf(Long submissionId) {
        if (!submissions.existsById(submissionId)) throw notFound(submissionId);
        return reviews.findBySubmissionIdOrderByCreatedAtDescIdDesc(submissionId);
    }

    /** Removes the personal data and the text. A second request returns the first tombstone. */
    @Transactional
    public Submission erase(Long submissionId, String reason, User actor) {
        Submission submission = lock(submissionId);
        if (submission.isErased()) return submission;

        String cleanReason = reason == null || reason.isBlank() ? "Not stated" : reason.trim();
        if (cleanReason.length() > 500) throw new IllegalArgumentException("reason can have at most 500 characters.");

        submission.setErased(true);
        submission.setErasedAt(LocalDateTime.now());
        submission.setErasureReason(cleanReason);
        submission.setStatus(Submission.ERASED);
        submission.setStudentName(ERASED_NAME);
        submission.setStudentEmail(null);
        submission.setFilename("erased"); // A filename often holds the student name.
        submission.setRawText(null);
        submission.setSimilarityScore(null);
        submission.setEvaluatedResult(null, null, null);
        submission.setSubmitterUserId(null);
        submission.setMatchedSourcesJson(null);
        submission.setTopMatchId(null);
        submission.setTopMatchName(null);
        submission.setTopMatchScore(null);
        ledger.sealTombstone(submission);
        submissions.save(submission);
        submissions.relabelTopMatch(submissionId, ERASED_NAME);
        log.info("Submission {} erased by user {}", submissionId, actor.getId());
        return submission;
    }

    private Submission lock(Long id) {
        return submissions.findLockedById(id).orElseThrow(() -> notFound(id));
    }

    private static NoSuchElementException notFound(Long id) {
        return new NoSuchElementException("Submission not found with ID: " + id);
    }

    private static ReviewDecision parse(String decision) {
        try {
            return ReviewDecision.valueOf(decision == null ? "" : decision.trim().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException unknown) {
            throw new IllegalArgumentException("decision must be CONFIRMED, DISMISSED, or NEEDS_INFO.");
        }
    }
}
