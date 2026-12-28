package com.veritas.backend.service;

import com.veritas.backend.model.Submission;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

import static org.junit.jupiter.api.Assertions.*;

public class AuditLedgerServiceTest {

    private final AuditLedgerService ledgerService = new AuditLedgerService();

    @Test
    public void testCalculateSha256ProducesAccurateDigest() {
        String input = "Distributed consensus algorithms ensure node clusters reach agreement.";
        String hash1 = ledgerService.calculateSha256(input);
        String hash2 = ledgerService.calculateSha256(input);

        assertNotNull(hash1);
        assertEquals(64, hash1.length());
        assertEquals(hash1, hash2, "SHA-256 must be deterministic");
    }

    @Test
    public void testSealSubmissionGeneratesValidLedgerRecord() {
        Submission sub = new Submission(1L, "Arjun Patel", "arjun.p@cs.university.edu", "raft_impl.py", "def election(): pass");
        sub.setId(101L);

        String ledgerHash = ledgerService.sealSubmission(sub);

        assertNotNull(ledgerHash);
        assertTrue(ledgerHash.startsWith("0x"));
        assertEquals(sub.getLedgerHash(), ledgerHash);
        assertNotNull(sub.getAuditReportJson());
        assertTrue(sub.getAuditReportJson().contains("SEALED_ON_LEDGER"));
        assertTrue(sub.getAuditReportJson().contains("Arjun Patel"));
    }

    @Test
    public void testVerifyIntegrityConfirmsUntamperedSubmission() {
        Submission sub = new Submission(1L, "Sarah Jenkins", "sarah.j@cs.university.edu", "byzantine.py", "class StateMachine: pass");
        sub.setId(105L);

        ledgerService.sealSubmission(sub);
        Map<String, Object> integrity = ledgerService.verifyIntegrity(sub);

        assertTrue((Boolean) integrity.get("isCryptographicallyValid"));
        assertFalse((Boolean) integrity.get("tamperDetected"));
        assertEquals(105L, integrity.get("submissionId"));
    }

    @Test
    public void testAnyOtherHashIsRejected() {
        Submission sub = new Submission(1L, "Sarah Jenkins", "sarah.j@cs.university.edu", "byzantine.py", "class StateMachine: pass");
        sub.setId(105L);
        ledgerService.sealSubmission(sub);
        String seal = sub.getLedgerHash();

        for (String forged : List.of("0x", "0xdeadbeef", "0x" + "0".repeat(64), seal.toUpperCase(), seal + "0")) {
            sub.setLedgerHash(forged);
            Map<String, Object> integrity = ledgerService.verifyIntegrity(sub);
            assertEquals(false, integrity.get("isCryptographicallyValid"), forged);
            assertEquals(true, integrity.get("tamperDetected"), forged);
        }
    }

    @Test
    public void testEveryRecordFieldIsSealed() {
        List<Consumer<Submission>> changes = List.of(
                s -> s.setRawText(s.getRawText() + " "),
                s -> s.setStudentName("Someone Else"),
                s -> s.setSimilarityScore(1.0),
                s -> s.setFinalMarks(100.0),
                s -> s.setSubmittedAt(s.getSubmittedAt().minusDays(1)));
        for (Consumer<Submission> change : changes) {
            Submission sub = new Submission(1L, "Sarah Jenkins", null, "byzantine.py", "class StateMachine: pass");
            sub.setId(105L);
            ledgerService.sealSubmission(sub);
            change.accept(sub);
            assertEquals("TAMPERED", ledgerService.verifyIntegrity(sub).get("integrityStatus"));
        }
    }

    @Test
    public void testStylometryLeafDependsOnTheText() {
        Submission a = new Submission(1L, "A", null, "a.txt", "One two three. One two three four five six seven.");
        Submission b = new Submission(1L, "A", null, "a.txt", "Completely different words appear here. Yes.");
        List<String> leavesA = (List<String>) ledgerService.generateSubmissionMerkleTree(a).get("leaves");
        List<String> leavesB = (List<String>) ledgerService.generateSubmissionMerkleTree(b).get("leaves");
        assertNotEquals(leavesA.get(2), leavesB.get(2));
    }

    @Test
    public void testStylometryValues() {
        // Words: a a b c. Sentences: 1 word and 3 words. Mean 2, standard deviation 1.
        TextStylometry s = TextStylometry.of("a. A b c.");
        assertEquals(4, s.words());
        assertEquals(2, s.sentences());
        assertEquals(0.75, s.typeTokenRatio(), 1e-9);
        assertEquals(10_000.0 * (4 + 1 + 1 - 4) / 16, s.yulesK(), 1e-9);
        assertEquals(0.5, s.burstiness(), 1e-9);
        assertEquals(0, TextStylometry.of(" ").words());
    }

    @Test
    public void testLegacySealIsNotReportedAsTampering() {
        Submission sub = new Submission(1L, "Old Row", null, "old.txt", "old text");
        sub.setId(9L);
        sub.setLedgerHash("0x" + "ab".repeat(32));
        sub.setAuditReportJson("{\"contentSha256\":\"0x" + ledgerService.calculateSha256("old text") + "\"}");
        Map<String, Object> integrity = ledgerService.verifyIntegrity(sub);
        assertEquals("LEGACY_SEAL", integrity.get("integrityStatus"));
        assertEquals(false, integrity.get("isCryptographicallyValid"));
        assertEquals(false, integrity.get("tamperDetected"));

        sub.setRawText("changed text");
        assertEquals("TAMPERED", ledgerService.verifyIntegrity(sub).get("integrityStatus"));
    }

    @Test
    public void testGenerateSubmissionMerkleTreeProducesHierarchicalTopology() {
        Submission sub = new Submission(1L, "David Chen", "david.c@cs.university.edu", "consensus.py", "def paxos(): return True");
        sub.setId(103L);

        Map<String, Object> tree = ledgerService.generateSubmissionMerkleTree(sub);

        assertNotNull(tree);
        assertNotNull(tree.get("merkleRoot"));
        assertTrue(((String) tree.get("merkleRoot")).startsWith("0x"));

        List<String> leaves = (List<String>) tree.get("leaves");
        assertEquals(4, leaves.size());

        List<String> intermediates = (List<String>) tree.get("intermediates");
        assertEquals(2, intermediates.size());

        // Verify intermediate 0 is SHA-256(leaf 0 + leaf 1)
        String expectedH01 = ledgerService.calculateSha256(leaves.get(0) + leaves.get(1));
        assertEquals(expectedH01, intermediates.get(0));

        // Verify intermediate 1 is SHA-256(leaf 2 + leaf 3)
        String expectedH23 = ledgerService.calculateSha256(leaves.get(2) + leaves.get(3));
        assertEquals(expectedH23, intermediates.get(1));

        // Verify root is SHA-256(H01 + H23)
        String expectedRoot = ledgerService.calculateSha256(expectedH01 + expectedH23);
        assertEquals(expectedRoot, tree.get("rawMerkleRoot"));
    }

    @Test
    public void testVerifyMerkleProofValidatesPristineAndRejectsTamperedLeaves() {
        Submission sub = new Submission(1L, "Elena Rostova", "elena.r@cs.university.edu", "vector_clock.py", "class LamportClock: pass");
        sub.setId(102L);

        Map<String, Object> tree = ledgerService.generateSubmissionMerkleTree(sub);
        String merkleRoot = (String) tree.get("merkleRoot");
        List<String> leaves = (List<String>) tree.get("leaves");
        Map<String, List<Map<String, Object>>> proofs = (Map<String, List<Map<String, Object>>>) tree.get("proofs");

        // Verify Leaf 0 (Raw Text) proof path
        List<Map<String, Object>> leaf0Proof = proofs.get("0");
        boolean isProofValid = ledgerService.verifyMerkleProof(leaves.get(0), leaf0Proof, merkleRoot);
        assertTrue(isProofValid, "Merkle Proof for pristine Leaf 0 must evaluate to true");

        // Verify Leaf 2 (Stylometry) proof path
        List<Map<String, Object>> leaf2Proof = proofs.get("2");
        boolean isLeaf2Valid = ledgerService.verifyMerkleProof(leaves.get(2), leaf2Proof, merkleRoot);
        assertTrue(isLeaf2Valid, "Merkle Proof for pristine Leaf 2 must evaluate to true");

        // Test Tampered Leaf Hash (Adversarial mutation)
        String tamperedLeafHash = ledgerService.calculateSha256("MALICIOUS_SUBMISSION_TAMPERED_BY_ATTACKER");
        boolean isTamperAccepted = ledgerService.verifyMerkleProof(tamperedLeafHash, leaf0Proof, merkleRoot);
        assertFalse(isTamperAccepted, "Merkle Proof must mathematically reject tampered leaf hash");
    }
}
