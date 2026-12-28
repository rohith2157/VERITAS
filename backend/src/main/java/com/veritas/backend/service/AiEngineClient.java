package com.veritas.backend.service;

import com.veritas.backend.exception.AiEngineException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Calls the Python AI engine.
 * Comparisons fall back to a word-overlap measure when the engine is down.
 * The fallback result always carries degraded=true. AI forensics has no fallback.
 */
@Service
public class AiEngineClient {

    private static final Logger log = LoggerFactory.getLogger(AiEngineClient.class);

    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(3);
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(60);
    private static final Duration HEALTH_TIMEOUT = Duration.ofSeconds(3);
    private static final Pattern WORD = Pattern.compile("[\\p{L}\\p{N}_]+");
    // The same limits as core/similarity.py in the AI engine.
    private static final int MIN_WORDS = 3;
    private static final int ADEQUATE_WORDS = 50;
    private static final Set<HttpStatus> PASS_THROUGH = EnumSet.of(HttpStatus.BAD_REQUEST, HttpStatus.CONTENT_TOO_LARGE,
            HttpStatus.UNSUPPORTED_MEDIA_TYPE, HttpStatus.UNPROCESSABLE_CONTENT);

    private final RestClient restClient;
    private final RestClient healthClient;
    private final ObjectMapper json = JsonMapper.builder().build();

    public AiEngineClient(@Value("${veritas.ai-engine.url:http://localhost:8000}") String aiEngineUrl) {
        String baseUrl = normaliseUrl(aiEngineUrl, System.getenv("RENDER") != null);
        log.info("AI engine address: {}", baseUrl);

        // HTTP/2 is the JDK default. It sends an h2c upgrade on plain HTTP. Uvicorn then drops the
        // request body and answers 422. HTTP/1.1 prevents this.
        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(CONNECT_TIMEOUT)
                .build();
        this.restClient = client(http, baseUrl, READ_TIMEOUT);
        this.healthClient = client(http, baseUrl, HEALTH_TIMEOUT);
    }

    private static RestClient client(HttpClient http, String baseUrl, Duration readTimeout) {
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(readTimeout);
        return RestClient.builder().requestFactory(factory).baseUrl(baseUrl).build();
    }

    /**
     * Adds a scheme to a bare host. The Render blueprint gives a host without a scheme.
     * A local host or a host with a port uses http. Every other host uses https.
     * On Render, a name without a dot is a service name, and its public domain is NAME.onrender.com.
     */
    static String normaliseUrl(String url, boolean onRender) {
        String value = url == null ? "" : url.trim().replaceAll("/+$", "");
        if (value.isEmpty()) return "http://localhost:8000";
        if (value.matches("(?i)^https?://.*")) return value;

        String host = value.replaceFirst("[/:].*$", "");
        boolean hasPort = value.matches("^[^/]*:\\d+.*");
        if (hasPort || host.equalsIgnoreCase("localhost") || host.matches("[0-9.]+")) return "http://" + value;
        if (host.contains(".")) return "https://" + value;
        return onRender ? "https://" + value + ".onrender.com" : "http://" + value;
    }

    public boolean isUp() {
        try {
            return healthClient.get().uri("/health").retrieve().toBodilessEntity().getStatusCode().is2xxSuccessful();
        } catch (RestClientException ex) {
            log.debug("AI engine health check failed: {}", ex.getMessage());
            return false;
        }
    }

    public Map<String, Object> compare1to1(String textA, String textB, String titleA, String titleB, boolean excludeQuotes, boolean excludeBiblio) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("text_a", textA);
        payload.put("text_b", textB);
        payload.put("title_a", titleA);
        payload.put("title_b", titleB);
        payload.put("exclude_quotes", excludeQuotes);
        payload.put("exclude_bibliography", excludeBiblio);
        try {
            return post("/api/v1/compare/one-to-one", payload);
        } catch (AiEngineException.Unavailable ex) {
            return degraded(fallbackCompare1to1(textA, textB, titleA, titleB), ex);
        }
    }

    public Map<String, Object> compareCohort(List<Map<String, Object>> documents, double threshold) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("documents", documents);
        payload.put("collusion_threshold", threshold);
        payload.put("exclude_quotes", true);
        payload.put("exclude_bibliography", true);
        try {
            return post("/api/v1/compare/many-to-many", payload);
        } catch (AiEngineException.Unavailable ex) {
            return degraded(fallbackCohortMatrix(documents, threshold), ex);
        }
    }

    /** Throws AiEngineException.Unavailable when the engine is down. A guess would be a false result. */
    public Map<String, Object> detectAiForensics(String text) {
        return post("/api/v1/detect/ai-forensics", Map.of("text", text));
    }

    public Map<String, Object> detectCodeAst(String codeA, String codeB, String language) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("code_a", codeA);
        payload.put("code_b", codeB);
        payload.put("language", language);
        try {
            return post("/api/v1/detect/code-ast", payload);
        } catch (AiEngineException.Unavailable ex) {
            return degraded(fallbackCodeAst(codeA, codeB, language), ex);
        }
    }

    /** ocrRequired means that the file is a scan, so it has no text to read. */
    public record Extraction(String text, boolean ocrRequired) {}

    /** Extracts the text of a PDF or Word file. */
    public Extraction extractText(String filename, byte[] content) {
        LinkedMultiValueMap<String, Object> form = new LinkedMultiValueMap<>();
        form.add("file", new ByteArrayResource(content) {
            @Override
            public String getFilename() { return filename; }
        });
        Map<String, Object> result = send("/api/v1/extract-text", MediaType.MULTIPART_FORM_DATA, form);
        boolean ocrRequired = result.get("metadata") instanceof Map<?, ?> metadata && Boolean.TRUE.equals(metadata.get("ocr_required"));
        return new Extraction(result.get("text") instanceof String text ? text : "", ocrRequired);
    }

    private Map<String, Object> post(String path, Map<String, Object> payload) {
        return send(path, MediaType.APPLICATION_JSON, payload);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> send(String path, MediaType contentType, Object body) {
        try {
            Map<String, Object> result = restClient.post().uri(path).contentType(contentType).body(body)
                    .retrieve().body(Map.class);
            if (result == null) throw new AiEngineException.Unavailable("The AI engine sent an empty answer.", null);
            return result;
        } catch (RestClientResponseException ex) {
            HttpStatusCode status = ex.getStatusCode();
            if (status.is4xxClientError()) {
                log.warn("AI engine rejected {} with status {}", path, status.value());
                HttpStatusCode answer = PASS_THROUGH.contains(HttpStatus.resolve(status.value())) ? status : HttpStatus.BAD_GATEWAY;
                throw new AiEngineException.Rejected(answer, status.value(), engineDetail(ex), ex);
            }
            log.warn("AI engine failed on {} with status {}", path, status.value());
            throw new AiEngineException.Unavailable("The AI engine failed with status " + status.value() + ".", ex);
        } catch (RestClientException ex) {
            log.warn("AI engine did not answer {}: {}", path, ex.getMessage());
            throw new AiEngineException.Unavailable("The AI engine is not reachable.", ex);
        }
    }

    /** FastAPI sends {"detail": "text"} or {"detail": [{"msg": "text"}]}. */
    private String engineDetail(RestClientResponseException ex) {
        try {
            JsonNode detail = json.readTree(ex.getResponseBodyAsString()).path("detail");
            if (detail.isString()) return detail.asString();
            List<String> messages = new ArrayList<>();
            for (JsonNode item : detail) {
                if (item.path("msg").isString() && messages.size() < 3) messages.add(item.path("msg").asString());
            }
            if (!messages.isEmpty()) return String.join(" ", messages);
        } catch (RuntimeException notJson) {
            log.debug("AI engine error body is not JSON");
        }
        return "no detail given";
    }

    // --- Fallback comparisons: real word overlap, never a claim about fingerprints or syntax trees ---

    private static Map<String, Object> degraded(Map<String, Object> result, AiEngineException.Unavailable cause) {
        result.put("engine", "Java word-overlap fallback");
        result.put("degraded", true);
        result.put("degradedReason", cause.getReason()
                + " This score is a basic word overlap. It has no passage matching and no syntax analysis.");
        return result;
    }

    private static Set<String> words(Object text) {
        Set<String> set = new HashSet<>();
        if (text instanceof String value) {
            Matcher matcher = WORD.matcher(value);
            while (matcher.find()) set.add(matcher.group().toLowerCase(Locale.ROOT));
        }
        return set;
    }

    private record Overlap(int shared, int total) {
        static Overlap of(Set<String> a, Set<String> b) {
            int shared = 0;
            for (String word : a) if (b.contains(word)) shared++;
            return new Overlap(shared, a.size() + b.size() - shared);
        }

        double percent() {
            return total == 0 ? 0.0 : Math.round(1000.0 * shared / total) / 10.0;
        }
    }

    private Map<String, Object> fallbackCompare1to1(String textA, String textB, String titleA, String titleB) {
        Overlap overlap = Overlap.of(words(textA), words(textB));
        Map<String, Object> res = new HashMap<>();
        res.put("status", "success");
        res.put("title_a", titleA);
        res.put("title_b", titleB);
        res.put("similarity_score", overlap.percent());
        res.put("similarity_percentage", overlap.percent());
        res.put("jaccard_score", overlap.percent());
        res.put("jaccard_coefficient", overlap.percent() / 100.0);
        res.put("shared_words_count", overlap.shared());
        res.put("total_unique_words", overlap.total());
        res.put("matched_segments", List.of());
        return res;
    }

    private Map<String, Object> fallbackCohortMatrix(List<Map<String, Object>> documents, double threshold) {
        int n = documents.size();
        List<Set<String>> wordSets = documents.stream().map(d -> words(d.get("text"))).toList();
        int[] lengths = documents.stream().mapToInt(d -> TextStylometry.of(String.valueOf(d.get("text"))).words()).toArray();
        double[][] matrix = new double[n][n];
        List<Map<String, Object>> flaggedPairs = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            matrix[i][i] = 100.0;
            for (int j = i + 1; j < n; j++) {
                double score = Overlap.of(wordSets.get(i), wordSets.get(j)).percent();
                matrix[i][j] = score;
                matrix[j][i] = score;
                if (score >= threshold) {
                    Map<String, Object> pair = new HashMap<>();
                    pair.put("doc_a_id", documents.get(i).get("id"));
                    pair.put("doc_a_name", documents.get(i).get("name"));
                    pair.put("doc_b_id", documents.get(j).get("id"));
                    pair.put("doc_b_name", documents.get(j).get("name"));
                    pair.put("similarity_score", score);
                    int shortest = Math.min(lengths[i], lengths[j]);
                    Map<String, Object> evidence = new HashMap<>();
                    evidence.put("level", shortest < ADEQUATE_WORDS ? "low" : "adequate");
                    evidence.put("note", shortest < ADEQUATE_WORDS ? "The shorter text has only " + shortest + " words." : null);
                    pair.put("evidence", evidence);
                    flaggedPairs.add(pair);
                }
            }
        }
        flaggedPairs.sort(Comparator.comparingDouble(p -> -(double) p.get("similarity_score")));

        List<List<Double>> rows = new ArrayList<>();
        for (double[] row : matrix) rows.add(Arrays.stream(row).boxed().toList());

        Map<String, Object> res = new HashMap<>();
        res.put("status", "success");
        res.put("cohort_size", n);
        res.put("similarity_matrix", rows);
        res.put("flagged_pairs", flaggedPairs);
        res.put("collusion_clusters", List.of());
        List<Map<String, Object>> tooShort = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            if (lengths[i] < MIN_WORDS) {
                Map<String, Object> doc = new HashMap<>();
                doc.put("id", documents.get(i).get("id"));
                doc.put("name", documents.get(i).get("name"));
                doc.put("word_count", lengths[i]);
                tooShort.add(doc);
            }
        }
        res.put("summary", Map.of("total_documents", n, "low_evidence_documents", tooShort));
        return res;
    }

    private Map<String, Object> fallbackCodeAst(String codeA, String codeB, String language) {
        Overlap overlap = Overlap.of(words(codeA), words(codeB));
        Map<String, Object> res = new HashMap<>();
        res.put("status", "success");
        res.put("language", language);
        res.put("similarity_score", overlap.percent());
        res.put("similarity_percentage", overlap.percent());
        res.put("ast_equivalence_percentage", null);
        res.put("structural_verdict", null);
        return res;
    }
}
