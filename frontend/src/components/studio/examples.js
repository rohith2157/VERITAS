/* Example text from data/sample_documents. Each title starts with "Example" so a report shows its origin. */
const TEXT = {
  original: `Distributed consensus algorithms ensure that a cluster of nodes can agree on values despite network partitions. 
Raft simplifies consensus by decomposing it into leader election, log replication, and safety guarantees. 
A leader is elected via randomized heartbeat timers to prevent split-vote scenarios. 
Once established, all client state transitions flow strictly through the leader before being committed to follower logs.
Append-only logs guarantee consistent state machine replication across all participating replicas.
`,
  copied: `Distributed consensus algorithms ensure that a cluster of nodes can agree on values despite network partitions. 
Raft simplifies consensus by decomposing it into leader election, log replication, and safety guarantees. 
A leader is elected via randomized heartbeat timers to prevent split-vote scenarios. 
Once established, client state transitions flow strictly through the leader before being committed to follower logs.
Append-only logs guarantee consistent state machine replication across all participating replicas.
`,
  paraphrased: `In distributed computation frameworks, consensus protocols permit an interconnected cluster of computing entities to establish collective agreement on mutable state values even during catastrophic communication disruptions. 
The Raft architecture renders consensus comprehensible by fragmenting the algorithmic process into distinct sub-problems: designated authority selection, sequential journal propagation, and operational invariants.
A presiding coordinator is designated through stochastic interval timers so as to diminish simultaneous ballot deadlocks.
Following confirmation of dominance, all transactional operations are channeled exclusively through the designated authority prior to persistent recording in subordinate registers.
`,
  independent: `Photosynthesis represents the biological mechanism where photosynthetic organisms convert solar irradiance into chemical energy. 
Chlorophyll molecules capture photon wavelengths within the thylakoid membranes, facilitating light-dependent enzymatic cascades.
The Calvin cycle subsequently fixes atmospheric carbon dioxide into glucose molecules through enzyme catalysis.
`,
  lookalike: `Distributed cons\u0435nsus \u0430lgorithms ensure th\u0430t a clust\u0435r of nod\u0435s can agree on values despite network partitions. 
R\u0430ft simplifies cons\u0435nsus by decomposing it into l\u0435ad\u0435r \u0435l\u0435ction, log r\u0435plic\u0430tion, and saf\u0435ty guarant\u0435\u0435s. 
A l\u0435ad\u0435r is \u0435l\u0435ct\u0435d via r\u0430ndomiz\u0435d h\u0435artb\u0435at tim\u0435rs.
`,
  pyA: `class RaftNode:
    def __init__(self, node_id, peers):
        self.node_id = node_id
        self.peers = peers
        self.state = 'FOLLOWER'
        self.current_term = 0
        self.voted_for = None
        self.log = []

    def start_election(self):
        self.state = 'CANDIDATE'
        self.current_term += 1
        self.voted_for = self.node_id
        votes = 1
        for peer in self.peers:
            if self.request_vote(peer, self.current_term, self.node_id):
                votes += 1
        if votes > len(self.peers) // 2:
            self.state = 'LEADER'
            return True
        return False
`,
  pyB: `# Raft protocol implementation by Rohan Gupta
class ConsensusClusterNode:
    def __init__(self, identifier, cluster_members):
        self.identifier = identifier
        self.cluster_members = cluster_members
        self.role = 'FOLLOWER'
        self.term_epoch = 0
        self.candidate_vote = None
        self.operation_log = []

    def initiate_leader_ballot(self):
        self.role = 'CANDIDATE'
        self.term_epoch += 1
        self.candidate_vote = self.identifier
        ballot_count = 1
        for member in self.cluster_members:
            if self.request_vote(member, self.term_epoch, self.identifier):
                ballot_count += 1
        if ballot_count > len(self.cluster_members) // 2:
            self.role = 'LEADER'
            return True
        return False
`,
  javaA: `package com.distributed.lock;

public class DistributedLockManager {
    private final String lockKey;
    private boolean isHeld;
    private long leaseExpiration;

    public DistributedLockManager(String lockKey) {
        this.lockKey = lockKey;
        this.isHeld = false;
        this.leaseExpiration = 0L;
    }

    public synchronized boolean acquireLock(long ttlMillis) {
        long now = System.currentTimeMillis();
        if (!isHeld || now > leaseExpiration) {
            this.isHeld = true;
            this.leaseExpiration = now + ttlMillis;
            return true;
        }
        return false;
    }

    public synchronized void releaseLock() {
        this.isHeld = false;
        this.leaseExpiration = 0L;
    }
}
`,
  javaB: `package com.consensus.mutex;

// Mutex coordinator adapted for high concurrency
public class MutexSyncCoordinator {
    private final String resourceId;
    private boolean activeState;
    private long expiryTimestamp;

    public MutexSyncCoordinator(String resourceId) {
        this.resourceId = resourceId;
        this.activeState = false;
        this.expiryTimestamp = 0L;
    }

    public synchronized boolean obtainLease(long duration) {
        long currentTime = System.currentTimeMillis();
        if (!activeState || currentTime > expiryTimestamp) {
            this.activeState = true;
            this.expiryTimestamp = currentTime + duration;
            return true;
        }
        return false;
    }

    public synchronized void unlockResource() {
        this.activeState = false;
        this.expiryTimestamp = 0L;
    }
}
`,
};

const line = (key, i) => TEXT[key].trim().split('\n')[i].trim();

/* Document B mixes copied, reordered, and new sentences, so the reader shows several passages. */
export const comparePair = {
  a: { title: 'Example: Student A essay', text: TEXT.original },
  b: {
    title: 'Example: mixed essay',
    text: [line('original', 3), line('paraphrased', 1), line('independent', 0), line('independent', 1), line('lookalike', 0), line('lookalike', 1)].join('\n'),
  },
};

export const cohort = [
  ['Example: Student A', TEXT.original, '2026-03-02T09:15'],
  ['Example: Student B', TEXT.copied, '2026-03-02T18:40'],
  ['Example: Student C', TEXT.paraphrased, '2026-03-03T08:05'],
  ['Example: Student D', TEXT.independent, '2026-03-01T20:30'],
  ['Example: Student E', TEXT.lookalike, '2026-03-03T10:20'],
].map(([name, text, submittedAt]) => ({ name, text, submittedAt }));

export const report = { title: 'Example: Student A essay', text: TEXT.original };

/* One citation has no reference, and one reference has no citation. */
export const citations = {
  title: 'Example: consensus literature review',
  text: `Consensus lets a cluster agree on one value even when some machines fail (Lamport, 1998).
Raft was designed to be easier to understand than earlier protocols (Ongaro & Ousterhout, 2014).
Later work relaxed the rule that all quorums must intersect (Howard et al., 2016).

References

Lamport, L. (1998). The part-time parliament. ACM Transactions on Computer Systems, 16(2), 133-169.
Ongaro, D., & Ousterhout, J. (2014). In search of an understandable consensus algorithm. USENIX Annual Technical Conference, 305-319.
Fischer, M. J., Lynch, N. A., & Paterson, M. S. (1985). Impossibility of distributed consensus with one faulty process. Journal of the ACM, 32(2), 374-382.
`,
};

export const codePairs = {
  python: [{ title: 'Example: raft_consensus_patel.py', text: TEXT.pyA }, { title: 'Example: raft_submission_gupta.py', text: TEXT.pyB }],
  java: [{ title: 'Example: DistributedLock_Arjun.java', text: TEXT.javaA }, { title: 'Example: DistributedLock_RohanClone.java', text: TEXT.javaB }],
};

export const style = {
  candidate: { title: 'Example: new essay', text: TEXT.paraphrased },
  priors: [
    { title: 'Example: prior essay 1', text: TEXT.original },
    { title: 'Example: prior essay 2', text: `${TEXT.independent}Together, these reactions move energy from light into sugar. Plants then use that sugar for growth, repair, and storage.\n` },
  ],
};
