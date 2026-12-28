// Real routes of both services. `access: 'faculty'` needs a faculty or auditor sign-in.
// `writes: true` changes stored data. `file` names the multipart field.
const AI = 'AI engine';
const GATEWAY = 'Gateway';
const TEXT = 'Distributed systems stay available when a node fails. A leader copies each log entry to its followers before it commits the entry.';
const TEXT_B = 'Distributed systems remain available when one node fails. The leader copies each log entry to its followers before it commits that entry.';
const PEERS = [
  { id: 'a', name: 'First document', text: TEXT },
  { id: 'b', name: 'Second document', text: TEXT_B },
];

const get = (path, title, extra) => ({ method: 'GET', path, title, ...extra });
const post = (path, title, body, extra) => ({ method: 'POST', path, title, body, ...extra });
const faculty = { access: 'faculty' };
const facultyWrite = { access: 'faculty', writes: true };

const GROUPS = [
  [GATEWAY, 'System', [
    get('/api/studio/health', 'Gateway health'),
    get('/api/system/status', 'Status of the gateway, engine, and database'),
    get('/api/studio/system-metrics', 'Gateway memory and processors'),
    get('/api/analytics/overview', 'Totals and distributions'),
  ]],
  [GATEWAY, 'Accounts', [
    get('/api/auth/me', 'Signed-in user'),
    post('/api/auth/login', 'Sign in', { email: '', password: '' }),
    post('/api/auth/register', 'Create an account', { name: '', email: '', password: '', role: 'STUDENT', institution: '' }, { writes: true }),
    post('/api/auth/demo', 'Demo sign-in', { type: 'faculty' }),
  ]],
  [GATEWAY, 'Classrooms', [
    get('/api/classrooms', 'List classrooms'),
    get('/api/classrooms/{classroomId}/assignments', 'List assignments'),
    get('/api/classrooms/assignments/{assignmentId}', 'Assignment and its rubric rules'),
    get('/api/classrooms/assignments/{assignmentId}/submissions', 'List submissions'),
    get('/api/classrooms/assignments/{assignmentId}/export.csv', 'Export submissions as CSV', faculty),
    post('/api/classrooms', 'Create a classroom', { name: '', subject: '', teacherName: '' }, facultyWrite),
    post('/api/classrooms/{classroomId}/assignments', 'Create an assignment', { title: '', description: '', prompt: '', maxMarks: 100, dueDate: '' }, facultyWrite),
    post('/api/classrooms/assignments/{assignmentId}/rubrics', 'Add a rubric rule', { minSimilarity: 20, maxSimilarity: 40, markPenalty: 10, isZeroFail: false, description: '' }, facultyWrite),
    post('/api/classrooms/assignments/{assignmentId}/submit', 'Add a submission', { studentName: '', studentEmail: '', filename: '', rawText: '' }, { writes: true }),
    post('/api/classrooms/assignments/{assignmentId}/bulk', 'Upload a ZIP file', undefined, { ...facultyWrite, file: 'file' }),
    post('/api/classrooms/assignments/{assignmentId}/evaluate', 'Evaluate the cohort', undefined, facultyWrite),
  ]],
  [GATEWAY, 'Reviews and ledger', [
    get('/api/submissions/{submissionId}/reviews', 'Review history'),
    post('/api/submissions/{submissionId}/reviews', 'Record a decision', { decision: 'NEEDS_INFO', note: '' }, facultyWrite),
    post('/api/submissions/{submissionId}/erase', 'Erase a submission permanently', { reason: '' }, facultyWrite),
    get('/api/classrooms/submissions/{submissionId}/verify', 'Check the integrity seal'),
    get('/api/classrooms/submissions/{submissionId}/merkle', 'Merkle tree of a submission'),
    get('/api/classrooms/assignments/{assignmentId}/submissions/{submissionId}/certificate', 'Certificate data'),
    get('/api/classrooms/ledger/blocks', 'Sealed records'),
    post('/api/classrooms/ledger/merkle/verify', 'Verify a Merkle proof', { leafHash: '', proof: [], expectedRoot: '' }),
    post('/api/classrooms/ugc2018/evaluate', 'UGC 2018 level for a score', { similarityScore: 35 }),
  ]],
  [GATEWAY, 'Analysis through the gateway', [
    post('/api/studio/compare-1to1', 'Compare two texts', { text_a: TEXT, text_b: TEXT_B, title_a: 'First document', title_b: 'Second document' }),
    post('/api/studio/cohort-matrix', 'Compare a group', { documents: PEERS, collusion_threshold: 25 }),
    post('/api/studio/ai-forensics', 'AI writing signals', { text: TEXT }),
    post('/api/studio/code-ast', 'Compare code structure', { code_a: 'def add(a, b):\n    return a + b', code_b: 'def total(x, y):\n    return x + y', language: 'python' }),
    get('/api/graph/nodes', 'Similarity graph nodes'),
    get('/api/graph/collusion-chains', 'Similarity graph links'),
  ]],
  [AI, 'Comparison', [
    get('/health', 'Engine health'),
    post('/api/v1/compare/one-to-one', 'Compare two texts', { text_a: TEXT, text_b: TEXT_B }),
    post('/api/v1/compare/many-to-many', 'Compare every pair in a group', { documents: PEERS, collusion_threshold: 25 }),
    post('/api/v1/compare/one-to-many', 'Compare one text with a corpus', { query_document: PEERS[0], corpus: [PEERS[1]] }),
    post('/api/v1/compare/many-to-one', 'Compare a group with a reference', { documents: [PEERS[1]], reference_document: PEERS[0] }),
    post('/api/v1/semantic/compare', 'Compare meaning', { text_a: TEXT, text_b: TEXT_B }),
  ]],
  [AI, 'Text and code analysis', [
    post('/api/v1/report/full', 'Full text report', { text: TEXT, title: 'Sample' }),
    post('/api/v1/detect/ai-forensics', 'AI writing signals', { text: TEXT }),
    post('/api/v1/stylometry/analyze', 'Writing style measures', { text: TEXT }),
    post('/api/v1/detect/citations', 'Check citations', { text: 'Raft separates leader election from log replication (Ongaro, 2014).\n\nReferences\nOngaro, D. (2014). In search of an understandable consensus algorithm.' }),
    post('/api/v1/sanitize/homoglyphs', 'Find look-alike and hidden characters', { text: 'The w\u043Erd here has a Cyrillic letter.' }),
    post('/api/v1/detect/code-ast', 'Compare code structure', { code_a: 'def add(a, b):\n    return a + b', code_b: 'def total(x, y):\n    return x + y', language: 'python' }),
    post('/api/v1/ast/normalize', 'Normalize code', { code: 'def add(a, b):\n    return a + b', language: 'python' }),
    post('/api/v1/extract-text', 'Extract text from a file', undefined, { file: 'file' }),
    post('/api/v1/ocr/extract', 'Read text from an image', { filename: 'scan.png', base64_data: '' }),
  ]],
  [AI, 'Search index and compliance', [
    post('/api/v1/vector/index', 'Add a text to the index', { doc_id: 'sample-1', text: TEXT }, { writes: true }),
    post('/api/v1/vector/search', 'Search the index', { query_text: 'log replication', top_k: 5, threshold: 0 }),
    post('/api/v1/compliance/ugc-2018', 'UGC 2018 report', { text: TEXT, raw_similarity: 35, student_name: 'Sample', course_name: 'Sample', user_role: 'STUDENT' }),
    post('/api/v1/compliance/dpdp-2023/verify', 'Record consent', { student_id: 'sample-1', student_age: 20 }, { writes: true }),
  ]],
];

export const ENDPOINT_GROUPS = GROUPS.map(([service, name, items]) => ({
  id: `${service}/${name}`,
  service,
  name,
  items: items.map((item) => ({ ...item, service, id: `${item.method} ${item.path}` })),
}));
