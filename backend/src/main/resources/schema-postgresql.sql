-- ============================================================================
-- VERITAS OPTIONAL POSTGRESQL GRAPH SCHEMA
-- ============================================================================

-- Hibernate creates the relational tables (classrooms, assignments, submissions, veritas_users).
-- This script adds only the optional graph tables. Run it by hand.

-- 1. Graph Topology: Nodes (Students, Documents, Source Corpus, Citations)
CREATE TABLE IF NOT EXISTS graph_nodes (
    node_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_type VARCHAR(50) NOT NULL, -- STUDENT, SUBMISSION, CORPUS_DOC, EXTERNAL_SOURCE
    label VARCHAR(255) NOT NULL,
    properties JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. Graph Topology: Edges (Collusion, Derivation, Citations, AST Clone)
CREATE TABLE IF NOT EXISTS graph_edges (
    edge_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_node UUID NOT NULL REFERENCES graph_nodes(node_id) ON DELETE CASCADE,
    target_node UUID NOT NULL REFERENCES graph_nodes(node_id) ON DELETE CASCADE,
    relationship VARCHAR(50) NOT NULL, -- COPIED_FROM, DERIVED_FROM, AST_CLONE, CITATION_EXCLUSION
    weight DOUBLE PRECISION NOT NULL DEFAULT 1.0, -- Similarity percentage (0.0 - 100.0)
    time_delta_minutes INT DEFAULT 0,
    direction VARCHAR(50) DEFAULT 'DIRECTED',
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. High-Performance Indices for Graph Traversal
CREATE INDEX IF NOT EXISTS idx_graph_edges_source ON graph_edges(source_node);
CREATE INDEX IF NOT EXISTS idx_graph_edges_target ON graph_edges(target_node);
CREATE INDEX IF NOT EXISTS idx_graph_edges_rel ON graph_edges(relationship);

-- 4. Recursive CTE View for Multi-Hop Collusion Chain & Patient Zero Tracing
CREATE OR REPLACE VIEW view_collusion_chains AS
WITH RECURSIVE collusion_path AS (
    -- Anchor: direct edges exceeding 25.0% collusion threshold
    SELECT 
        e.source_node,
        e.target_node,
        1 AS depth,
        e.weight AS initial_similarity,
        e.time_delta_minutes,
        ARRAY[e.source_node, e.target_node] AS path_nodes
    FROM graph_edges e
    WHERE e.relationship IN ('COPIED_FROM', 'DERIVED_FROM', 'AST_CLONE')
      AND e.weight >= 25.0

    UNION ALL

    -- Recursive traversal: follow who copied from the copier
    SELECT 
        p.source_node,
        e.target_node,
        p.depth + 1,
        p.initial_similarity,
        p.time_delta_minutes + e.time_delta_minutes,
        p.path_nodes || e.target_node
    FROM collusion_path p
    JOIN graph_edges e ON p.target_node = e.source_node
    WHERE NOT (e.target_node = ANY(p.path_nodes)) -- Prevent cycle infinite loops
      AND p.depth < 10
)
SELECT 
    source_node AS patient_zero_node,
    target_node AS derived_copy_node,
    depth AS hops,
    initial_similarity AS similarity_score,
    time_delta_minutes
FROM collusion_path;
