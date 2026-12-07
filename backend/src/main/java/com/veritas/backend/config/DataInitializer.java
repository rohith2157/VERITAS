package com.veritas.backend.config;

import com.veritas.backend.auth.AuthService;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Classroom;
import com.veritas.backend.model.Role;
import com.veritas.backend.model.Submission;
import com.veritas.backend.repository.ClassroomRepository;
import com.veritas.backend.repository.SubmissionRepository;
import com.veritas.backend.service.AuditLedgerService;
import com.veritas.backend.service.ClassroomService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.CommandLineRunner;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.util.List;

/**
 * Seeds one demo classroom into an empty database. It never removes data.
 * The demo submissions are pending. Only an evaluation gives them a score.
 */
@Component
public class DataInitializer implements CommandLineRunner {

    private static final Logger log = LoggerFactory.getLogger(DataInitializer.class);

    private static final String DEMO_CLASSROOM = "CS 401: Distributed Systems & Cryptographic Protocols";

    private static final String DEMO_STUDENT_FILE = "raft_consensus_patel.py";

    /** Older versions stored invented scores with exactly these reasons. No evaluation writes them. */
    private static final List<String> INVENTED_REASONS = List.of(
            "Clean Pass (Verified Ledger)",
            "82% Collusion with Arjun Patel (Section 2)",
            "14 Cyrillic Homoglyphs Neutralized",
            "Synthetic AI Perplexity < 15",
            "Clean Pass (Canonical AST)");

    private final ClassroomService classroomService;
    private final ClassroomRepository classroomRepository;
    private final SubmissionRepository submissionRepository;
    private final AuditLedgerService auditLedgerService;
    private final AuthService authService;
    private final boolean demoEnabled;

    public DataInitializer(ClassroomService classroomService,
                           ClassroomRepository classroomRepository,
                           SubmissionRepository submissionRepository,
                           AuditLedgerService auditLedgerService,
                           AuthService authService,
                           @Value("${veritas.demo.enabled:false}") boolean demoEnabled) {
        this.classroomService = classroomService;
        this.classroomRepository = classroomRepository;
        this.submissionRepository = submissionRepository;
        this.auditLedgerService = auditLedgerService;
        this.authService = authService;
        this.demoEnabled = demoEnabled;
    }

    @Override
    @Transactional
    public void run(String... args) {
        resetInventedScores();
        if (!demoEnabled) return;
        if (classroomRepository.count() == 0) seedDemo();
        linkDemoStudent();
    }

    /** Changes old seeded rows back to pending demo rows. */
    private void resetInventedScores() {
        List<Submission> rows = submissionRepository.findByPenaltyReasonIn(INVENTED_REASONS);
        for (Submission row : rows) {
            row.setDemo(true);
            row.setStatus(Submission.PENDING);
            row.setSimilarityScore(null);
            row.setEvaluatedResult(null, null, null);
            auditLedgerService.sealSubmission(row);
            submissionRepository.save(row);
            classroomRepository.findById(classroomService.getAssignment(row.getAssignmentId()).getClassroomId())
                    .filter(c -> DEMO_CLASSROOM.equals(c.getName()))
                    .ifPresent(c -> {
                        c.setDemo(true);
                        classroomRepository.save(c);
                    });
        }
        if (!rows.isEmpty()) log.info("Removed the invented scores of {} old demo submissions", rows.size());
    }

    /** The demo student account owns the seeded row of Arjun Patel, so the student view has content. */
    private void linkDemoStudent() {
        List<Submission> rows = submissionRepository.findByFilenameAndDemoTrueAndSubmitterUserIdIsNull(DEMO_STUDENT_FILE);
        if (rows.isEmpty()) return;
        Long demoStudentId = authService.demoUser(Role.STUDENT).getId();
        for (Submission row : rows) {
            row.setSubmitterUserId(demoStudentId);
            submissionRepository.save(row);
        }
    }

    private void seedDemo() {
        Classroom classroom = classroomService.createClassroom(
                DEMO_CLASSROOM,
                "Computer Science",
                "Dr. Evelyn Chen",
                null,
                true
        );
        classroom.setJoinCode("CS-401-DEMO");
        classroomRepository.save(classroom);

        Assignment assignment = classroomService.createAssignment(
                classroom.getId(),
                "Assignment 3: Raft Consensus & Byzantine Fault Tolerance",
                "Implement cluster leader election, log replication, and safety guarantees with fault tolerance.",
                "Compare Raft and Paxos consensus algorithms. Implement randomized timer leader election.",
                100.0,
                LocalDate.now().plusDays(14).toString()
        );

        String codeArjun = "# Raft Consensus Implementation\n" +
                "# Author: Arjun Patel (arjun.p@cs.university.edu)\n" +
                "import time, random\n\n" +
                "class RaftClusterNode:\n" +
                "    def __init__(self, node_id, peers):\n" +
                "        self.node_id = node_id\n" +
                "        self.peers = peers\n" +
                "        self.term = 0\n" +
                "        self.voted_for = None\n" +
                "        self.log = []\n" +
                "        self.state = 'FOLLOWER'\n" +
                "        self.election_timeout = random.uniform(0.15, 0.30)\n\n" +
                "    def run_election(self):\n" +
                "        self.state = 'CANDIDATE'\n" +
                "        self.term += 1\n" +
                "        self.voted_for = self.node_id\n" +
                "        votes = 1\n" +
                "        for peer in self.peers:\n" +
                "            if self.send_vote_request(peer, self.term, self.node_id):\n" +
                "                votes += 1\n" +
                "        if votes > len(self.peers) // 2:\n" +
                "            self.state = 'LEADER'\n";
        seed(assignment, "Arjun Patel", "arjun.p@cs.university.edu", DEMO_STUDENT_FILE, codeArjun);

        String codeRohan = "# Raft Consensus Implementation\n" +
                "# Author: Rohan Gupta (rohan.g@cs.university.edu)\n" +
                "import time, random\n\n" +
                "class RaftClusterNode:\n" +
                "    def __init__(self, node_id, peers):\n" +
                "        self.node_id = node_id\n" +
                "        self.peers = peers\n" +
                "        self.term = 0\n" +
                "        self.voted_for = None\n" +
                "        self.log = []\n" +
                "        self.state = 'FOLLOWER'\n" +
                "        self.election_timeout = random.uniform(0.15, 0.30)\n\n" +
                "    def run_election(self):\n" +
                "        self.state = 'CANDIDATE'\n" +
                "        self.term += 1\n" +
                "        self.voted_for = self.node_id\n" +
                "        votes = 1\n" +
                "        for peer in self.peers:\n" +
                "            if self.send_vote_request(peer, self.term, self.node_id):\n" +
                "                votes += 1\n" +
                "        if votes > len(self.peers) // 2:\n" +
                "            self.state = 'LEADER'\n";
        seed(assignment, "Rohan Gupta", "rohan.g@cs.university.edu", "raft_submission_gupta.py", codeRohan);

        String codeElena = "# Raft Cluster Invariants\n" +
                "# Author: Elena Rostova (elena.r@cs.university.edu)\n" +
                "# Thіѕ іѕ а dіѕtrіbutеd соnѕеnѕuѕ mесhаnіѕm wіth hоmоglурhѕ\n" +
                "class RaftReplica:\n" +
                "    def __init__(self, replica_id):\n" +
                "        self.replica_id = replica_id\n" +
                "        self.commit_index = 0\n" +
                "        self.log_entries = []\n" +
                "    def sync_log(self, entries):\n" +
                "        self.log_entries.extend(entries)\n";
        seed(assignment, "Elena Rostova", "elena.r@cs.university.edu", "raft_elena_final.py", codeElena);

        String codeDavid = "# Consensus Mechanism Overview\n" +
                "# Author: David Chen (david.c@cs.university.edu)\n" +
                "# In distributed computing, consensus protocols represent pivotal mechanisms.\n" +
                "# Furthermore, state machine replication guarantees cluster consistency.\n" +
                "# In summary, the Raft consensus protocol delivers robust fault tolerance.\n" +
                "def replicate_consensus_entries(cluster, payload):\n" +
                "    for node in cluster:\n" +
                "        node.append_entries(payload)\n" +
                "    return True\n";
        seed(assignment, "David Chen", "david.c@cs.university.edu", "consensus_david.py", codeDavid);

        String codeSarah = "# Formal Byzantine Fault Tolerant State Machine\n" +
                "# Author: Sarah Jenkins (sarah.j@cs.university.edu)\n" +
                "class ByzantineStateMachine:\n" +
                "    def __init__(self, quorum_size: int):\n" +
                "        self.quorum_size = quorum_size\n" +
                "        self.view_number = 0\n" +
                "        self.certificates = set()\n\n" +
                "    def verify_quorum(self, proofs):\n" +
                "        valid_count = sum(1 for p in proofs if p.is_valid())\n" +
                "        return valid_count >= 2 * (self.quorum_size // 3) + 1\n";
        seed(assignment, "Sarah Jenkins", "sarah.j@cs.university.edu", "jenkins_raft_impl.py", codeSarah);

        log.info("Seeded demo classroom {} with 5 pending submissions", classroom.getId());
    }

    private void seed(Assignment assignment, String name, String email, String filename, String text) {
        classroomService.createSubmission(assignment.getId(), name, email, filename, text, true, null);
    }
}
