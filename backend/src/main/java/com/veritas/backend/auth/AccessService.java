package com.veritas.backend.auth;

import com.veritas.backend.model.Classroom;
import com.veritas.backend.model.Role;
import com.veritas.backend.model.Submission;
import com.veritas.backend.model.User;
import com.veritas.backend.repository.SubmissionSummary;
import com.veritas.backend.service.ClassroomService;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.NoSuchElementException;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * Decides which rows a caller can read and change.
 * Real staff read all rows. Demo staff read demo rows only, because anyone can open a demo session.
 * A student reads only the rows that this account submitted. An email address is not a proof of identity.
 */
@Service
public class AccessService {

    private final ClassroomService classroomService;

    public AccessService(ClassroomService classroomService) {
        this.classroomService = classroomService;
    }

    public static boolean isStaff(User user) {
        return user != null && user.getRole() != Role.STUDENT;
    }

    private static boolean canRead(User user, boolean demoRow, Long submitterUserId) {
        if (user == null) return false;
        if (isStaff(user)) return !user.isDemo() || demoRow;
        return user.getId().equals(submitterUserId);
    }

    public static boolean canRead(User user, SubmissionSummary row) {
        return canRead(user, Boolean.TRUE.equals(row.demo()), row.submitterUserId());
    }

    /** Answers 404 for a row of another person, so that the answer does not confirm that the row exists. */
    public Submission readable(User user, Long submissionId) {
        Submission row = classroomService.getSubmission(submissionId);
        if (!canRead(user, row.isDemo(), row.getSubmitterUserId())) {
            throw new NoSuchElementException("Submission not found with ID: " + submissionId);
        }
        return row;
    }

    /**
     * Keeps the rows that the caller can read, and removes each match with a row that the caller cannot read.
     * It changes the given objects, so pass only detached rows that no code saves later.
     */
    public List<Submission> visible(User user, List<Submission> rows) {
        List<Submission> readable = rows.stream().filter(s -> canRead(user, s.isDemo(), s.getSubmitterUserId())).toList();
        Set<Long> ids = isStaff(user) ? readable.stream().map(Submission::getId).collect(Collectors.toSet()) : Set.of();
        for (Submission row : readable) {
            if (!isStaff(user)) row.setMatchedSourcesJson(null);
            if (row.getTopMatchId() != null && !ids.contains(row.getTopMatchId())) {
                row.setTopMatchId(null);
                row.setTopMatchName(null);
                row.setTopMatchScore(null);
            }
        }
        return readable;
    }

    public void checkClassroomWrite(User user, Long classroomId) {
        Classroom classroom = classroomService.getClassroom(classroomId);
        if (user != null && user.isDemo() && !classroom.isDemo()) throw demoOnly();
    }

    public void checkAssignmentWrite(User user, Long assignmentId) {
        checkClassroomWrite(user, classroomService.getAssignment(assignmentId).getClassroomId());
    }

    public void checkSubmissionWrite(User user, Long submissionId) {
        if (user.isDemo() && !classroomService.getSubmission(submissionId).isDemo()) throw demoOnly();
    }

    private static ResponseStatusException demoOnly() {
        return new ResponseStatusException(HttpStatus.FORBIDDEN, "A demo account can change demo data only.");
    }
}
