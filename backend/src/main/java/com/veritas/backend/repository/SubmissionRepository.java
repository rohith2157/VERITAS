package com.veritas.backend.repository;

import com.veritas.backend.model.Submission;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.stereotype.Repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

@Repository
public interface SubmissionRepository extends JpaRepository<Submission, Long> {
    List<Submission> findByAssignmentIdOrderByIdAsc(Long assignmentId);

    long countByAssignmentId(Long assignmentId);

    List<Submission> findByPenaltyReasonIn(Collection<String> reasons);

    List<Submission> findByFilenameAndDemoTrueAndSubmitterUserIdIsNull(String filename);

    /** Locks the row. Evaluation, review, and erasure write the full row, so they must not overlap. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from Submission s where s.id = :id")
    Optional<Submission> findLockedById(Long id);

    /** Every submission that is not erased, without the document text. */
    @Query("""
            select new com.veritas.backend.repository.SubmissionSummary(
                s.id, s.assignmentId, s.studentName, s.studentEmail, s.similarityScore, s.status,
                s.reviewDecision, s.submittedAt, s.topMatchId, s.topMatchName, s.topMatchScore, s.demo,
                s.submitterUserId)
            from Submission s
            where s.erased is null or s.erased = false
            order by s.id""")
    List<SubmissionSummary> findSummaries();

    /** Removes the name of an erased student from the match columns of other submissions. */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("update Submission s set s.topMatchName = :label where s.topMatchId = :erasedId")
    int relabelTopMatch(Long erasedId, String label);
}
