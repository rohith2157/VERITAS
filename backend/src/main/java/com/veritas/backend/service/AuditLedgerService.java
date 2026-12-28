package com.veritas.backend.service;

import com.veritas.backend.model.Submission;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.*;

/**
 * Seals each submission with the root of a four-leaf SHA-256 Merkle tree.
 * One gateway computes and stores the seal. There is no distributed consensus.
 */
@Service
public class AuditLedgerService {

    /** Version 1 seals hashed constant values, so the current code cannot recompute them. */
    public static final int SEAL_VERSION = 2;

    public static final String VALIDATOR = "Veritas gateway (single instance)";

    private static final DateTimeFormatter TIME = DateTimeFormatter.ISO_LOCAL_DATE_TIME;

    private final ObjectMapper json = JsonMapper.builder().build();

    /**
     * Computes the SHA-256 hex digest for an input string.
     */
    public String calculateSha256(String input) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest((input == null ? "" : input).getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 is not available", e);
        }
    }

    /**
     * Builds the Merkle tree from the current field values:
     * Leaf 0: raw text. Leaf 1: text without whitespace. Leaf 2: stylometry. Leaf 3: record data.
     */
    public Map<String, Object> generateSubmissionMerkleTree(Submission submission) {
        if (submission.isErased()) return erasedTree(submission);

        String rawText = submission.getRawText() != null ? submission.getRawText() : "";
        TextStylometry stylometry = TextStylometry.of(rawText);

        Map<String, Object> telemetry = new LinkedHashMap<>();
        telemetry.put("id", submission.getId());
        telemetry.put("assignment", submission.getAssignmentId());
        telemetry.put("student", submission.getStudentName());
        telemetry.put("email", submission.getStudentEmail());
        telemetry.put("filename", submission.getFilename());
        telemetry.put("similarity", number(submission.getSimilarityScore()));
        telemetry.put("marks", number(submission.getFinalMarks()));
        telemetry.put("time", submission.getSubmittedAt() != null ? submission.getSubmittedAt().format(TIME) : null);

        String h0 = calculateSha256(rawText);
        String h1 = calculateSha256("NORMALISED::" + rawText.replaceAll("\\s+", ""));
        String h2 = calculateSha256("STYLOMETRY::" + stylometry.canonical());
        // JSON quoting keeps two different records from producing the same leaf text.
        String h3 = calculateSha256("TELEMETRY::" + json.writeValueAsString(telemetry));

        String h01 = calculateSha256(h0 + h1);
        String h23 = calculateSha256(h2 + h3);
        String merkleRoot = calculateSha256(h01 + h23);

        // Each proof lists the sibling hashes from the leaf to the root.
        Map<String, List<Map<String, Object>>> proofs = new HashMap<>();
        proofs.put("0", List.of(step(1, h1, "right"), step(2, h23, "right")));
        proofs.put("1", List.of(step(1, h0, "left"), step(2, h23, "right")));
        proofs.put("2", List.of(step(1, h3, "right"), step(2, h01, "left")));
        proofs.put("3", List.of(step(1, h2, "left"), step(2, h01, "left")));

        Map<String, Object> result = new HashMap<>();
        result.put("merkleRoot", "0x" + merkleRoot);
        result.put("rawMerkleRoot", merkleRoot);
        result.put("leaves", List.of(h0, h1, h2, h3));
        result.put("leafLabels", List.of("0: Raw text", "1: Text without whitespace", "2: Stylometry", "3: Record data"));
        result.put("intermediates", List.of(h01, h23));
        result.put("proofs", proofs);
        result.put("stylometry", stylometry);
        result.put("validatorNode", VALIDATOR);
        result.put("treeTopology", "SHA-256 binary Merkle tree (depth 2, 4 leaves)");
        result.put("submissionId", submission.getId());
        result.put("studentName", submission.getStudentName());
        result.put("erased", false);
        return result;
    }

    private Map<String, Object> erasedTree(Submission submission) {
        String tombstone = submission.getLedgerHash() != null ? submission.getLedgerHash() : "";
        Map<String, Object> result = new HashMap<>();
        result.put("merkleRoot", tombstone);
        result.put("rawMerkleRoot", tombstone.startsWith("0x") ? tombstone.substring(2) : tombstone);
        result.put("leaves", List.of());
        result.put("leafLabels", List.of());
        result.put("intermediates", List.of());
        result.put("proofs", Map.of());
        result.put("validatorNode", VALIDATOR);
        result.put("treeTopology", "Tombstone hash (the content is erased)");
        result.put("submissionId", submission.getId());
        result.put("studentName", submission.getStudentName());
        result.put("erased", true);
        return result;
    }

    private static Map<String, Object> step(int level, String siblingHash, String direction) {
        return Map.of("level", level, "siblingHash", siblingHash, "direction", direction);
    }

    private static String number(Double value) {
        return value == null ? null : String.format(Locale.ROOT, "%.2f", value);
    }

    /**
     * Rebuilds the root from a leaf hash and its sibling path, and compares it with the expected root.
     */
    public boolean verifyMerkleProof(String leafHash, List<Map<String, Object>> proof, String expectedRoot) {
        if (leafHash == null || proof == null || expectedRoot == null) return false;

        String currentHash = stripPrefix(leafHash);
        for (Map<String, Object> step : proof) {
            if (!(step.get("siblingHash") instanceof String sibling)) return false;
            currentHash = "right".equalsIgnoreCase(String.valueOf(step.get("direction")))
                    ? calculateSha256(currentHash + stripPrefix(sibling))
                    : calculateSha256(stripPrefix(sibling) + currentHash);
        }
        return currentHash.equalsIgnoreCase(stripPrefix(expectedRoot));
    }

    private static String stripPrefix(String hash) {
        return hash.startsWith("0x") ? hash.substring(2) : hash;
    }

    /**
     * Seals the submission. The submission must have its database id.
     */
    public String sealSubmission(Submission submission) {
        String root = (String) generateSubmissionMerkleTree(submission).get("merkleRoot");
        submission.setLedgerHash(root);
        submission.setSealVersion(SEAL_VERSION);

        Map<String, Object> report = new LinkedHashMap<>();
        report.put("txHash", root);
        report.put("merkleRoot", root);
        report.put("contentSha256", "0x" + calculateSha256(submission.getRawText()));
        report.put("sealVersion", SEAL_VERSION);
        report.put("timestamp", submission.getSubmittedAt() != null ? submission.getSubmittedAt().format(TIME) : null);
        report.put("sealedAt", LocalDateTime.now().format(TIME));
        report.put("student", submission.getStudentName());
        report.put("studentEmail", submission.getStudentEmail());
        report.put("validator", VALIDATOR);
        report.put("status", "SEALED_ON_LEDGER");
        report.put("treeTopology", "SHA-256 binary Merkle tree (4 leaves)");
        submission.setAuditReportJson(json.writeValueAsString(report));
        return root;
    }

    /**
     * Replaces the seal of an erased submission with a tombstone hash.
     * The hash covers only data that stays in the row, so verification can recompute it.
     */
    public String sealTombstone(Submission submission) {
        String tombstone = tombstoneHash(submission);
        submission.setLedgerHash(tombstone);
        submission.setSealVersion(SEAL_VERSION);
        submission.setAuditReportJson(null);
        return tombstone;
    }

    private String tombstoneHash(Submission submission) {
        Map<String, Object> record = new LinkedHashMap<>();
        record.put("id", submission.getId());
        record.put("assignment", submission.getAssignmentId());
        record.put("erasedAt", submission.getErasedAt() != null ? submission.getErasedAt().format(TIME) : null);
        record.put("reason", submission.getErasureReason());
        return "0x" + calculateSha256("TOMBSTONE::" + json.writeValueAsString(record));
    }

    /**
     * Recomputes the seal from the stored record and compares it exactly.
     * integrityStatus is VALID, TAMPERED, UNSEALED, LEGACY_SEAL, or ERASED.
     */
    public Map<String, Object> verifyIntegrity(Submission submission) {
        Map<String, Object> merkleTree = generateSubmissionMerkleTree(submission);
        String sealed = submission.getLedgerHash();
        String recomputed = submission.isErased() ? tombstoneHash(submission) : (String) merkleTree.get("merkleRoot");
        boolean matches = recomputed.equals(sealed);

        String status;
        String message;
        if (submission.isErased()) {
            status = matches ? "ERASED" : "TAMPERED";
            message = matches
                    ? "The content was erased on request. The tombstone hash is intact."
                    : "The erasure record does not match its tombstone hash.";
        } else if (sealed == null || sealed.isBlank()) {
            status = "UNSEALED";
            message = "This submission has no seal.";
        } else if (matches) {
            status = "VALID";
            message = "The stored record matches its seal.";
        } else if (submission.getSealVersion() == null && legacyContentMatches(submission)) {
            status = "LEGACY_SEAL";
            message = "An older version made this seal. The text matches its stored hash. Evaluate the assignment to seal it again.";
        } else {
            status = "TAMPERED";
            message = "The stored record does not match its seal.";
        }

        Map<String, Object> verification = new HashMap<>();
        verification.put("submissionId", submission.getId());
        verification.put("studentName", submission.getStudentName());
        verification.put("recomputedMerkleRoot", recomputed);
        verification.put("sealedLedgerHash", sealed);
        verification.put("validatorNode", VALIDATOR);
        verification.put("merkleTree", merkleTree);
        verification.put("integrityStatus", status);
        verification.put("message", message);
        verification.put("isCryptographicallyValid", matches);
        verification.put("tamperDetected", "TAMPERED".equals(status));
        verification.put("erased", submission.isErased());
        if (submission.isErased()) {
            verification.put("tombstoneHash", sealed);
            verification.put("erasedAt", submission.getErasedAt());
        }
        verification.put("verifiedAt", LocalDateTime.now().format(TIME));
        return verification;
    }

    /** A new seal must not hide an earlier change of the record. */
    public boolean mayReseal(Submission submission) {
        return !Boolean.TRUE.equals(verifyIntegrity(submission).get("tamperDetected"));
    }

    private boolean legacyContentMatches(Submission submission) {
        if (submission.getAuditReportJson() == null) return false;
        try {
            JsonNode stored = json.readTree(submission.getAuditReportJson()).get("contentSha256");
            return stored != null && ("0x" + calculateSha256(submission.getRawText())).equals(stored.asString());
        } catch (RuntimeException invalidJson) {
            return false;
        }
    }
}
