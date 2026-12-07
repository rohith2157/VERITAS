package com.veritas.backend.controller;

import com.veritas.backend.auth.PublicAccess;
import com.veritas.backend.service.AiEngineClient;
import org.springframework.boot.SpringBootVersion;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static com.veritas.backend.controller.Payloads.*;

@RestController
@RequestMapping("/api/studio")
public class StudioController {

    private final AiEngineClient aiEngineClient;

    public StudioController(AiEngineClient aiEngineClient) {
        this.aiEngineClient = aiEngineClient;
    }

    @GetMapping("/health")
    @PublicAccess
    public Map<String, String> health() {
        return Map.of(
                "status", "UP",
                "gateway", "Veritas Gateway (Spring Boot " + SpringBootVersion.getVersion() + ")",
                "java_version", System.getProperty("java.version"));
    }

    @GetMapping("/system-metrics")
    @PublicAccess
    public Map<String, Object> systemMetrics() {
        Runtime rt = Runtime.getRuntime();
        Map<String, Object> metrics = new HashMap<>();
        metrics.put("status", "UP");
        metrics.put("allocated_memory_mb", (rt.totalMemory() - rt.freeMemory()) / (1024 * 1024));
        metrics.put("total_memory_mb", rt.totalMemory() / (1024 * 1024));
        metrics.put("max_memory_mb", rt.maxMemory() / (1024 * 1024));
        metrics.put("available_processors", rt.availableProcessors());
        metrics.put("timestamp", Instant.now());
        return metrics;
    }

    @PostMapping("/compare-1to1")
    @PublicAccess
    public Map<String, Object> compare1to1(@RequestBody Map<String, Object> payload) {
        return aiEngineClient.compare1to1(requiredText(payload, "text_a"), requiredText(payload, "text_b"),
                text(payload, "title_a", "Document A"), text(payload, "title_b", "Document B"),
                flag(payload, "exclude_quotes", true), flag(payload, "exclude_bibliography", true));
    }

    public record CohortRequest(List<Map<String, Object>> documents, Double collusion_threshold) {}

    @PostMapping("/cohort-matrix")
    @PublicAccess
    public Map<String, Object> cohortMatrix(@RequestBody CohortRequest request) {
        if (request.documents() == null || request.documents().size() < 2) {
            throw new IllegalArgumentException("documents needs at least two documents.");
        }
        return aiEngineClient.compareCohort(request.documents(), request.collusion_threshold() == null ? 25.0 : request.collusion_threshold());
    }

    /** Answers 503 when the AI engine is down. There is no fallback. */
    @PostMapping("/ai-forensics")
    @PublicAccess
    public Map<String, Object> aiForensics(@RequestBody Map<String, Object> payload) {
        return aiEngineClient.detectAiForensics(requiredText(payload, "text"));
    }

    @PostMapping("/code-ast")
    @PublicAccess
    public Map<String, Object> codeAst(@RequestBody Map<String, Object> payload) {
        return aiEngineClient.detectCodeAst(requiredText(payload, "code_a"), requiredText(payload, "code_b"),
                text(payload, "language", "python"));
    }
}
