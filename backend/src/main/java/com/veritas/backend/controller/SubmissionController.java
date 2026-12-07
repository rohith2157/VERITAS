package com.veritas.backend.controller;

import com.veritas.backend.auth.AccessService;
import com.veritas.backend.auth.AuthInterceptor;
import com.veritas.backend.auth.RequireRole;
import com.veritas.backend.model.ReviewDecision;
import com.veritas.backend.model.Role;
import com.veritas.backend.model.Submission;
import com.veritas.backend.model.SubmissionReview;
import com.veritas.backend.model.User;
import com.veritas.backend.service.ReviewService;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.time.LocalDateTime;
import java.util.List;

@RestController
@RequestMapping("/api/submissions")
public class SubmissionController {

    public record ReviewRequest(String decision, String note) {}
    public record EraseRequest(String reason) {}
    public record EraseResult(String status, String tombstoneHash, LocalDateTime erasedAt) {}

    private final ReviewService reviewService;
    private final AccessService access;

    public SubmissionController(ReviewService reviewService, AccessService access) {
        this.reviewService = reviewService;
        this.access = access;
    }

    @PostMapping("/{id}/reviews")
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public SubmissionReview review(@PathVariable Long id, @RequestBody ReviewRequest body,
                                   @RequestAttribute(AuthInterceptor.USER) User user) {
        access.checkSubmissionWrite(user, id);
        return reviewService.review(id, body.decision(), body.note(), user);
    }

    public record ReviewView(Long id, ReviewDecision decision, String note, String reviewerName, Instant createdAt) {}

    /** Newest first. A student gets a null note, because a staff note can name a classmate. */
    @GetMapping("/{id}/reviews")
    @RequireRole
    public List<ReviewView> reviews(@PathVariable Long id, @RequestAttribute(AuthInterceptor.USER) User user) {
        access.readable(user, id);
        return reviewService.reviewsOf(id).stream().map(r -> new ReviewView(r.getId(), r.getDecision(),
                AccessService.isStaff(user) ? r.getNote() : null, r.getReviewerName(), r.getCreatedAt())).toList();
    }

    @PostMapping("/{id}/erase")
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public EraseResult erase(@PathVariable Long id, @RequestBody(required = false) EraseRequest body,
                             @RequestAttribute(AuthInterceptor.USER) User user) {
        access.checkSubmissionWrite(user, id);
        Submission erased = reviewService.erase(id, body == null ? null : body.reason(), user);
        return new EraseResult(Submission.ERASED, erased.getLedgerHash(), erased.getErasedAt());
    }
}
