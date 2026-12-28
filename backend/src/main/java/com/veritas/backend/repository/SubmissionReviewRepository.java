package com.veritas.backend.repository;

import com.veritas.backend.model.SubmissionReview;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.List;

public interface SubmissionReviewRepository extends JpaRepository<SubmissionReview, Long> {
    List<SubmissionReview> findBySubmissionIdOrderByCreatedAtDescIdDesc(Long submissionId);
}
