package com.veritas.backend.service;

import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Classroom;
import com.veritas.backend.model.RubricRule;
import com.veritas.backend.model.Submission;
import com.veritas.backend.model.User;
import com.veritas.backend.repository.*;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.security.SecureRandom;
import java.time.format.DateTimeFormatter;
import java.util.*;

/** Classrooms, assignments, rubrics, submissions, and their ledger records. */
@Service
public class ClassroomService {

    /** Longest document text in characters. The AI engine rejects a longer text. */
    public static final int MAX_TEXT = 500_000;

    private static final String CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
    private static final DateTimeFormatter LEDGER_TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm");

    private final ClassroomRepository classroomRepository;
    private final AssignmentRepository assignmentRepository;
    private final RubricRuleRepository rubricRuleRepository;
    private final SubmissionRepository submissionRepository;
    private final RubricService rubricService;
    private final AuditLedgerService auditLedgerService;
    private final SecureRandom random = new SecureRandom();

    public ClassroomService(ClassroomRepository classroomRepository,
                            AssignmentRepository assignmentRepository,
                            RubricRuleRepository rubricRuleRepository,
                            SubmissionRepository submissionRepository,
                            RubricService rubricService,
                            AuditLedgerService auditLedgerService) {
        this.classroomRepository = classroomRepository;
        this.assignmentRepository = assignmentRepository;
        this.rubricRuleRepository = rubricRuleRepository;
        this.submissionRepository = submissionRepository;
        this.rubricService = rubricService;
        this.auditLedgerService = auditLedgerService;
    }

    // --- Classrooms ---

    public Classroom createClassroom(String name, String subject, String teacherName, String semester, boolean demo) {
        String joinCode;
        do {
            StringBuilder code = new StringBuilder("VTS-");
            for (int i = 0; i < 6; i++) code.append(CODE_LETTERS.charAt(random.nextInt(CODE_LETTERS.length())));
            joinCode = code.toString();
        } while (classroomRepository.findByJoinCode(joinCode).isPresent());

        Classroom classroom = new Classroom(requireText(name, "name", 255), subject, teacherName, joinCode);
        classroom.setSemester(semester);
        classroom.setDemo(demo);
        classroom = classroomRepository.save(classroom);
        classroom.setStatistics(0, 0, null);
        return classroom;
    }

    public List<Classroom> getAllClassrooms() {
        return withStatistics(classroomRepository.findAll());
    }

    public Classroom getClassroom(Long id) {
        Classroom classroom = classroomRepository.findById(id)
                .orElseThrow(() -> new NoSuchElementException("Classroom not found with ID: " + id));
        return withStatistics(List.of(classroom)).getFirst();
    }

    private List<Classroom> withStatistics(List<Classroom> classrooms) {
        Map<Long, Long> classroomOfAssignment = new HashMap<>();
        Map<Long, Integer> openAssignments = new HashMap<>();
        for (Assignment assignment : assignmentRepository.findAll()) {
            classroomOfAssignment.put(assignment.getId(), assignment.getClassroomId());
            if (!"CLOSED".equals(assignment.getStatus())) openAssignments.merge(assignment.getClassroomId(), 1, Integer::sum);
        }
        Map<Long, List<SubmissionSummary>> submissions = new HashMap<>();
        for (SubmissionSummary summary : submissionRepository.findSummaries()) {
            submissions.computeIfAbsent(classroomOfAssignment.get(summary.assignmentId()), k -> new ArrayList<>()).add(summary);
        }
        for (Classroom classroom : classrooms) {
            List<SubmissionSummary> own = submissions.getOrDefault(classroom.getId(), List.of());
            long students = own.stream()
                    .map(s -> (s.studentEmail() != null ? s.studentEmail() : s.studentName()).toLowerCase(Locale.ROOT))
                    .distinct().count();
            OptionalDouble mean = own.stream().filter(SubmissionSummary::evaluated)
                    .mapToDouble(SubmissionSummary::similarityScore).average();
            classroom.setStatistics((int) students, openAssignments.getOrDefault(classroom.getId(), 0),
                    mean.isPresent() ? Math.round((100.0 - mean.getAsDouble()) * 10.0) / 10.0 : null);
        }
        return classrooms;
    }

    // --- Assignments and rubrics ---

    @Transactional
    public Assignment createAssignment(Long classroomId, String title, String description, String prompt, Double maxMarks, String dueDate) {
        if (!classroomRepository.existsById(classroomId)) {
            throw new NoSuchElementException("Classroom not found with ID: " + classroomId);
        }
        double max = maxMarks == null ? 100.0 : maxMarks;
        if (!(max > 0 && max <= 10_000)) throw new IllegalArgumentException("maxMarks must be more than 0 and at most 10000.");
        if (description != null && description.length() > 2000) {
            throw new IllegalArgumentException("description can have at most 2000 characters.");
        }
        Assignment saved = assignmentRepository.save(
                new Assignment(classroomId, requireText(title, "title", 255), description, prompt, max, dueDate));
        rubricRuleRepository.saveAll(rubricService.defaultRules(saved.getId(), max));
        return saved;
    }

    public List<Assignment> getAssignmentsByClassroom(Long classroomId) {
        return assignmentRepository.findByClassroomId(classroomId);
    }

    public Assignment getAssignment(Long id) {
        return assignmentRepository.findById(id)
                .orElseThrow(() -> new NoSuchElementException("Assignment not found with ID: " + id));
    }

    public List<RubricRule> getRubricRules(Long assignmentId) {
        return rubricRuleRepository.findByAssignmentId(assignmentId);
    }

    public RubricRule addRubricRule(Long assignmentId, RubricRule rule) {
        getAssignment(assignmentId);
        Double min = rule.getMinSimilarity();
        Double max = rule.getMaxSimilarity();
        if (min == null || max == null || !(min >= 0 && min < max && max <= 100)) {
            throw new IllegalArgumentException("minSimilarity must be less than maxSimilarity. Both must be from 0 to 100.");
        }
        if (!(rule.getDeductionPoints() >= 0)) throw new IllegalArgumentException("markPenalty must not be negative.");
        if (rule.getDescription() != null && rule.getDescription().length() > 200) {
            throw new IllegalArgumentException("description can have at most 200 characters.");
        }
        rule.setId(null); // A client id would replace the rule of another assignment.
        rule.setAssignmentId(assignmentId);
        return rubricRuleRepository.save(rule);
    }

    // --- Submissions ---

    @Transactional
    public Submission submitAssignment(Long assignmentId, String studentName, String studentEmail, String filename,
                                       String rawText, User submitter) {
        getAssignment(assignmentId);
        return createSubmission(assignmentId, studentName, studentEmail, filename, rawText,
                submitter != null && submitter.isDemo(), submitter == null ? null : submitter.getId());
    }

    /** Saves and seals one pending submission. The caller checks that the assignment exists. */
    @Transactional
    public Submission createSubmission(Long assignmentId, String studentName, String studentEmail, String filename,
                                       String rawText, boolean demo, Long submitterUserId) {
        // PostgreSQL cannot store the NUL character.
        String text = rawText == null ? "" : rawText.replace("\0", "");
        if (text.isBlank()) throw new IllegalArgumentException("The submission has no text.");
        if (text.length() > MAX_TEXT) {
            throw new ResponseStatusException(HttpStatus.CONTENT_TOO_LARGE, "The submission text can have at most " + MAX_TEXT + " characters.");
        }
        Submission submission = new Submission(assignmentId,
                optionalText(studentName, "studentName", "Unnamed student"),
                optionalText(studentEmail, "studentEmail", null),
                optionalText(filename, "filename", "submission.txt"),
                text);
        submission.setDemo(demo);
        submission.setSubmitterUserId(submitterUserId);
        // The seal covers the id, so the row must exist first.
        submissionRepository.save(submission);
        auditLedgerService.sealSubmission(submission);
        return submissionRepository.save(submission);
    }

    public List<Submission> getSubmissions(Long assignmentId) {
        return submissionRepository.findByAssignmentIdOrderByIdAsc(assignmentId);
    }

    public long countSubmissions(Long assignmentId) {
        return submissionRepository.countByAssignmentId(assignmentId);
    }

    public Submission getSubmission(Long id) {
        return submissionRepository.findById(id)
                .orElseThrow(() -> new NoSuchElementException("Submission not found with ID: " + id));
    }

    // --- Ledger ---

    public List<Submission> getAllSubmissions() {
        return submissionRepository.findAll();
    }

    /** One record for each submission, newest first. The height is the submission id. */
    public List<Map<String, Object>> ledgerBlocks(List<Submission> submissions) {
        List<Map<String, Object>> blocks = new ArrayList<>();
        for (Submission sub : submissions) {
            boolean sealed = sub.getLedgerHash() != null && !sub.getLedgerHash().isBlank();
            Map<String, Object> block = new HashMap<>();
            block.put("height", sub.getId());
            block.put("submissionId", sub.getId());
            block.put("hash", sealed ? sub.getLedgerHash() : null);
            block.put("txCount", 1);
            block.put("timestamp", sub.getSubmittedAt() != null ? sub.getSubmittedAt().format(LEDGER_TIME) : null);
            block.put("validator", AuditLedgerService.VALIDATOR);
            block.put("studentName", sub.getStudentName());
            block.put("studentEmail", sub.getStudentEmail());
            block.put("status", sub.isErased() ? "ERASED" : sealed ? "SEALED_ON_LEDGER" : "UNSEALED");
            block.put("demo", sub.isDemo());
            block.put("erased", sub.isErased());
            blocks.add(block);
        }
        blocks.sort(Comparator.comparing((Map<String, Object> b) -> (Long) b.get("height")).reversed());
        return blocks;
    }

    private static String requireText(String value, String field, int maxLength) {
        if (value == null || value.isBlank()) throw new IllegalArgumentException(field + " is required.");
        if (value.length() > maxLength) {
            throw new IllegalArgumentException(field + " can have at most " + maxLength + " characters.");
        }
        return value.trim();
    }

    private static String optionalText(String value, String field, String whenBlank) {
        String clean = value == null ? "" : value.replace("\0", "");
        return clean.isBlank() ? whenBlank : requireText(clean, field, 255);
    }
}
