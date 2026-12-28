package com.veritas.backend.service;

import com.veritas.backend.auth.AccessService;
import com.veritas.backend.model.User;
import com.veritas.backend.repository.SubmissionRepository;
import com.veritas.backend.repository.SubmissionSummary;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.BadSqlGrammarException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

import java.time.Duration;
import java.util.*;
import java.util.stream.Collectors;

/**
 * The similarity graph. It reads the PostgreSQL graph tables when they hold data.
 * If not, it derives the graph from the stored top match of each evaluated submission.
 */
@Service
public class GraphService {

    private static final Logger log = LoggerFactory.getLogger(GraphService.class);

    /** The same limit as view_collusion_chains in schema-postgresql.sql. */
    private static final double EDGE_THRESHOLD = 25.0;

    /** Older versions seeded five invented students with these fixed ids. They are not evidence. */
    private static final String INVENTED_IDS = Arrays.stream(new int[]{1, 2, 3, 4, 5})
            .mapToObj(d -> "'" + "11111111-1111-1111-1111-111111111111".replace('1', (char) ('0' + d)) + "'")
            .collect(Collectors.joining(","));

    private record Edge(SubmissionSummary earlier, SubmissionSummary later, double score, long minutes) {}

    private final JdbcTemplate jdbcTemplate;
    private final SubmissionRepository submissions;
    private final ObjectMapper json = JsonMapper.builder().build();

    public GraphService(JdbcTemplate jdbcTemplate, SubmissionRepository submissions) {
        this.jdbcTemplate = jdbcTemplate;
        this.submissions = submissions;
    }

    public List<Map<String, Object>> collusionChains(User caller) {
        List<Map<String, Object>> stored = !readsStoredGraph(caller) ? List.of() : query("SELECT c.patient_zero_node, n1.label AS patient_zero_name, "
                + "c.derived_copy_node, n2.label AS copy_name, c.hops, c.similarity_score, c.time_delta_minutes "
                + "FROM view_collusion_chains c "
                + "JOIN graph_nodes n1 ON c.patient_zero_node = n1.node_id "
                + "JOIN graph_nodes n2 ON c.derived_copy_node = n2.node_id "
                + "WHERE c.patient_zero_node NOT IN (" + INVENTED_IDS + ") AND c.derived_copy_node NOT IN (" + INVENTED_IDS + ")");
        if (!stored.isEmpty()) return stored;

        // Only direct matches. The order shows who submitted first. It does not prove who wrote first.
        return edges(visible(caller)).stream().map(edge -> {
            Map<String, Object> chain = new HashMap<>();
            chain.put("patient_zero_node", nodeId(edge.earlier()));
            chain.put("patient_zero_name", edge.earlier().studentName());
            chain.put("derived_copy_node", nodeId(edge.later()));
            chain.put("copy_name", edge.later().studentName());
            chain.put("hops", 1);
            chain.put("similarity_score", edge.score());
            chain.put("time_delta_minutes", edge.minutes());
            return chain;
        }).toList();
    }

    public Map<String, Object> graph(User caller) {
        List<Map<String, Object>> nodes = !readsStoredGraph(caller) ? List.of() : query("SELECT * FROM graph_nodes WHERE node_id NOT IN (" + INVENTED_IDS + ")");
        if (nodes.isEmpty()) return derivedGraph(visible(caller));
        List<Map<String, Object>> edges = query("SELECT * FROM graph_edges WHERE source_node NOT IN (" + INVENTED_IDS
                + ") AND target_node NOT IN (" + INVENTED_IDS + ")");
        nodes.forEach(node -> parseJson(node, "properties"));
        edges.forEach(edge -> parseJson(edge, "metadata"));
        return Map.of("nodes", nodes, "edges", edges);
    }

    /** The stored graph has no owner and no demo label, so only real staff read it. */
    private static boolean readsStoredGraph(User caller) {
        return AccessService.isStaff(caller) && !caller.isDemo();
    }

    /** An edge needs both of its rows, so a student gets no edge to a classmate. */
    private List<SubmissionSummary> visible(User caller) {
        return submissions.findSummaries().stream().filter(s -> AccessService.canRead(caller, s)).toList();
    }

    private Map<String, Object> derivedGraph(List<SubmissionSummary> all) {
        List<Map<String, Object>> nodes = all.stream().filter(SubmissionSummary::evaluated).map(s -> {
            Map<String, Object> properties = new HashMap<>();
            properties.put("submission_id", s.id());
            properties.put("assignment_id", s.assignmentId());
            properties.put("similarity_score", s.similarityScore());
            properties.put("status", s.status());
            properties.put("demo", Boolean.TRUE.equals(s.demo()));
            Map<String, Object> node = new HashMap<>();
            node.put("node_id", nodeId(s));
            node.put("entity_type", "SUBMISSION");
            node.put("label", s.studentName());
            node.put("properties", properties);
            return node;
        }).toList();

        List<Map<String, Object>> edges = edges(all).stream().map(e -> {
            Map<String, Object> edge = new HashMap<>();
            edge.put("edge_id", "match-" + e.earlier().id() + "-" + e.later().id());
            edge.put("source_node", nodeId(e.earlier()));
            edge.put("target_node", nodeId(e.later()));
            edge.put("relationship", "SIMILAR_TO");
            edge.put("weight", e.score());
            edge.put("time_delta_minutes", e.minutes());
            edge.put("metadata", Map.of("source", "top match of the last evaluation"));
            return edge;
        }).toList();
        return Map.of("nodes", nodes, "edges", edges);
    }

    /** One edge for each matched pair, from the earlier to the later submission, highest score first. */
    private static List<Edge> edges(List<SubmissionSummary> all) {
        Map<Long, SubmissionSummary> byId = all.stream().filter(SubmissionSummary::evaluated)
                .collect(Collectors.toMap(SubmissionSummary::id, s -> s));
        Map<List<Long>, Edge> edges = new LinkedHashMap<>();
        for (SubmissionSummary s : byId.values()) {
            SubmissionSummary match = s.topMatchId() == null ? null : byId.get(s.topMatchId());
            if (match == null || s.topMatchScore() == null || s.topMatchScore() < EDGE_THRESHOLD) continue;
            boolean known = s.submittedAt() != null && match.submittedAt() != null;
            boolean matchFirst = known && !match.submittedAt().equals(s.submittedAt())
                    ? match.submittedAt().isBefore(s.submittedAt()) : match.id() < s.id();
            SubmissionSummary earlier = matchFirst ? match : s;
            SubmissionSummary later = matchFirst ? s : match;
            long minutes = known ? Duration.between(earlier.submittedAt(), later.submittedAt()).toMinutes() : 0;
            edges.merge(List.of(earlier.id(), later.id()), new Edge(earlier, later, s.topMatchScore(), minutes),
                    (a, b) -> a.score() >= b.score() ? a : b);
        }
        return edges.values().stream().sorted(Comparator.comparingDouble(Edge::score).reversed()).toList();
    }

    private static String nodeId(SubmissionSummary s) {
        return "submission-" + s.id();
    }

    /** An empty list when the graph tables do not exist. H2 has no graph tables. */
    private List<Map<String, Object>> query(String sql) {
        try {
            return jdbcTemplate.queryForList(sql);
        } catch (BadSqlGrammarException missingTable) {
            log.debug("Graph tables are not available: {}", missingTable.getMessage());
            return List.of();
        }
    }

    /** PostgreSQL gives a jsonb column as an object whose text is JSON. */
    private void parseJson(Map<String, Object> row, String key) {
        Object value = row.get(key);
        if (value == null) return;
        try {
            row.put(key, json.readTree(value.toString()));
        } catch (RuntimeException notJson) {
            row.put(key, value.toString());
        }
    }
}
