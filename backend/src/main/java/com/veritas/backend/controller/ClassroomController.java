package com.veritas.backend.controller;

import com.veritas.backend.auth.AccessService;
import com.veritas.backend.auth.AuthInterceptor;
import com.veritas.backend.auth.PublicAccess;
import com.veritas.backend.auth.RequireRole;
import com.veritas.backend.model.*;
import com.veritas.backend.service.*;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;

import static com.veritas.backend.controller.Payloads.number;
import static com.veritas.backend.controller.Payloads.text;

@RestController
@RequestMapping("/api/classrooms")
public class ClassroomController {

    private final ClassroomService classroomService;
    private final EvaluationService evaluationService;
    private final BulkUploadService bulkUploadService;
    private final CsvExportService csvExportService;
    private final AuditLedgerService auditLedgerService;
    private final AccessService access;

    public ClassroomController(ClassroomService classroomService, EvaluationService evaluationService,
                               BulkUploadService bulkUploadService, CsvExportService csvExportService,
                               AuditLedgerService auditLedgerService, AccessService access) {
        this.classroomService = classroomService;
        this.evaluationService = evaluationService;
        this.bulkUploadService = bulkUploadService;
        this.csvExportService = csvExportService;
        this.auditLedgerService = auditLedgerService;
        this.access = access;
    }

    @PostMapping
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public Classroom createClassroom(@RequestBody Map<String, Object> payload, @RequestAttribute(AuthInterceptor.USER) User user) {
        return classroomService.createClassroom(text(payload, "name"), text(payload, "subject"),
                text(payload, "teacherName", user.getName()), text(payload, "semester"), user.isDemo());
    }

    @GetMapping
    @PublicAccess
    public List<Classroom> getAllClassrooms() {
        return classroomService.getAllClassrooms();
    }

    @GetMapping("/{id}")
    @PublicAccess
    public Classroom getClassroomById(@PathVariable Long id) {
        return classroomService.getClassroom(id);
    }

    @PostMapping("/{id}/assignments")
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public Assignment createAssignment(@PathVariable Long id, @RequestBody Map<String, Object> payload,
                                       @RequestAttribute(AuthInterceptor.USER) User user) {
        access.checkClassroomWrite(user, id);
        return classroomService.createAssignment(id, text(payload, "title"), text(payload, "description", ""),
                text(payload, "prompt", ""), number(payload, "maxMarks"), text(payload, "dueDate"));
    }

    @GetMapping("/{id}/assignments")
    @PublicAccess
    public List<Assignment> getAssignmentsByClassroom(@PathVariable Long id) {
        return classroomService.getAssignmentsByClassroom(id);
    }

    @GetMapping("/assignments/{assignmentId}")
    @PublicAccess
    public Map<String, Object> getAssignmentDetails(@PathVariable Long assignmentId) {
        Map<String, Object> res = new HashMap<>();
        res.put("assignment", classroomService.getAssignment(assignmentId));
        res.put("rubrics", classroomService.getRubricRules(assignmentId));
        res.put("submissions_count", classroomService.countSubmissions(assignmentId));
        return res;
    }

    /** Returns only the new row of the sender. A student who is logged in can read it again later. */
    @PostMapping("/assignments/{assignmentId}/submit")
    @PublicAccess(rejectInvalidToken = true)
    public Submission submitAssignment(@PathVariable Long assignmentId, @RequestBody Map<String, Object> payload,
                                       @RequestAttribute(value = AuthInterceptor.USER, required = false) User user) {
        access.checkAssignmentWrite(user, assignmentId);
        boolean student = user != null && user.getRole() == Role.STUDENT;
        return classroomService.submitAssignment(assignmentId,
                text(payload, "studentName", student ? user.getName() : null),
                text(payload, "studentEmail", student ? user.getEmail() : null),
                text(payload, "filename"), text(payload, "rawText"), user);
    }

    @PostMapping(path = "/assignments/{assignmentId}/bulk", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public BulkUploadService.BulkResult bulkUpload(@PathVariable Long assignmentId, @RequestParam("file") MultipartFile file,
                                                   @RequestAttribute(AuthInterceptor.USER) User user) {
        access.checkAssignmentWrite(user, assignmentId);
        return bulkUploadService.upload(assignmentId, file, user.isDemo());
    }

    @GetMapping("/assignments/{assignmentId}/export.csv")
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public ResponseEntity<byte[]> exportCsv(@PathVariable Long assignmentId, @RequestAttribute(AuthInterceptor.USER) User user) {
        classroomService.getAssignment(assignmentId);
        String csv = csvExportService.export(access.visible(user, classroomService.getSubmissions(assignmentId)));
        return ResponseEntity.ok()
                .contentType(new MediaType("text", "csv", StandardCharsets.UTF_8))
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment()
                        .filename("veritas-assignment-" + assignmentId + ".csv").build().toString())
                .body(csv.getBytes(StandardCharsets.UTF_8));
    }

    @GetMapping("/assignments/{assignmentId}/submissions")
    @RequireRole
    public List<Submission> getSubmissions(@PathVariable Long assignmentId, @RequestAttribute(AuthInterceptor.USER) User user) {
        return access.visible(user, classroomService.getSubmissions(assignmentId));
    }

    @PostMapping("/assignments/{assignmentId}/evaluate")
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public Map<String, Object> evaluateCohort(@PathVariable Long assignmentId, @RequestAttribute(AuthInterceptor.USER) User user) {
        access.checkAssignmentWrite(user, assignmentId);
        return evaluationService.evaluateAssignmentCohort(assignmentId, user.isDemo());
    }

    @PostMapping("/assignments/{assignmentId}/rubrics")
    @RequireRole({Role.FACULTY, Role.AUDITOR})
    public RubricRule addRubricRule(@PathVariable Long assignmentId, @RequestBody RubricRule rule,
                                    @RequestAttribute(AuthInterceptor.USER) User user) {
        access.checkAssignmentWrite(user, assignmentId);
        return classroomService.addRubricRule(assignmentId, rule);
    }

    @GetMapping("/ledger/blocks")
    @RequireRole
    public List<Map<String, Object>> getLedgerBlocks(@RequestAttribute(AuthInterceptor.USER) User user) {
        return classroomService.ledgerBlocks(access.visible(user, classroomService.getAllSubmissions()));
    }

    @GetMapping({"/submissions/{submissionId}/ledger", "/submissions/{submissionId}/verify"})
    @RequireRole
    public Map<String, Object> verifySubmission(@PathVariable Long submissionId, @RequestAttribute(AuthInterceptor.USER) User user) {
        return auditLedgerService.verifyIntegrity(access.readable(user, submissionId));
    }

    @GetMapping("/submissions/{submissionId}/merkle")
    @RequireRole
    public Map<String, Object> getSubmissionMerkleTree(@PathVariable Long submissionId, @RequestAttribute(AuthInterceptor.USER) User user) {
        return auditLedgerService.generateSubmissionMerkleTree(access.readable(user, submissionId));
    }

    public record MerkleProofRequest(String leafHash, List<Map<String, Object>> proof, String expectedRoot) {}

    @PostMapping("/ledger/merkle/verify")
    @PublicAccess
    public Map<String, Object> verifyMerkleProof(@RequestBody MerkleProofRequest request) {
        Map<String, Object> result = new HashMap<>();
        result.put("isProofValid", auditLedgerService.verifyMerkleProof(request.leafHash(), request.proof(), request.expectedRoot()));
        result.put("leafHash", request.leafHash());
        result.put("expectedRoot", request.expectedRoot());
        result.put("verifiedAt", java.time.LocalDateTime.now().toString());
        result.put("cryptographicStandard", "SHA-256 binary Merkle tree");
        return result;
    }

    @PostMapping("/ugc2018/evaluate")
    @PublicAccess
    public Ugc2018 evaluateUgc2018(@RequestBody Map<String, Object> payload) {
        return Ugc2018.reference(number(payload, "similarityScore"));
    }

    @GetMapping("/assignments/{assignmentId}/submissions/{submissionId}/certificate")
    @RequireRole
    public Map<String, Object> getSubmissionCertificate(@PathVariable Long assignmentId, @PathVariable Long submissionId,
                                                        @RequestAttribute(AuthInterceptor.USER) User user) {
        Submission submission = access.readable(user, submissionId);
        if (!submission.getAssignmentId().equals(assignmentId)) {
            throw new NoSuchElementException("Submission not found with ID: " + submissionId);
        }
        if (submission.isErased()) {
            throw new ResponseStatusException(HttpStatus.GONE, "This submission is erased. No certificate is available.");
        }
        Map<String, Object> integrity = auditLedgerService.verifyIntegrity(submission);
        String seal = submission.getLedgerHash();
        String sealId = seal == null ? null : seal.substring(2, 14).toUpperCase();

        Map<String, Object> certificate = new HashMap<>();
        certificate.put("certificate_id", sealId == null ? null : "CERT-" + submission.getId() + "-" + sealId.substring(0, 8));
        certificate.put("submission_id", submission.getId());
        certificate.put("student_name", submission.getStudentName());
        certificate.put("student_email", submission.getStudentEmail());
        certificate.put("filename", submission.getFilename());
        certificate.put("submitted_at", submission.getSubmittedAt());
        certificate.put("demo", submission.isDemo());
        certificate.put("merkle_root", seal);
        certificate.put("evidentiary_seal", sealId == null ? null : "SEAL-SHA256-" + sealId);
        certificate.put("evaluation_status", submission.getEvaluationStatus());
        certificate.put("peer_similarity_score", submission.getSimilarityScore());
        certificate.put("ugc_classification", submission.getSimilarityScore() == null || Submission.PENDING.equals(submission.getStatus())
                ? null : Ugc2018.classroom(submission.getSimilarityScore()));
        certificate.put("review_decision", submission.getReviewDecision());
        certificate.put("integrity_verification", integrity);
        certificate.put("merkle_tree", integrity.get("merkleTree"));
        certificate.put("validator_authority", AuditLedgerService.VALIDATOR);
        certificate.put("timestamp", Instant.now());
        return certificate;
    }
}
