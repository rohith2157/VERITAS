package com.veritas.backend.service;

import com.sun.net.httpserver.HttpServer;
import com.veritas.backend.exception.AiEngineException;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class AiEngineClientTest {

    private HttpServer server;
    private AiEngineClient client;

    private volatile int answerStatus = 200;
    private volatile String answerBody = "{\"status\":\"success\",\"similarity_percentage\":42.0}";
    private volatile String protocol;
    private volatile Map<String, List<String>> headers;
    private volatile String body;

    @BeforeEach
    void startEngine() throws Exception {
        server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        server.createContext("/", exchange -> {
            protocol = exchange.getProtocol();
            headers = exchange.getRequestHeaders();
            body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            byte[] bytes = answerBody.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "application/json");
            exchange.sendResponseHeaders(answerStatus, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        server.start();
        client = new AiEngineClient("127.0.0.1:" + server.getAddress().getPort());
    }

    @AfterEach
    void stopEngine() {
        server.stop(0);
    }

    private Map<String, Object> compare() {
        return client.compare1to1("alpha beta gamma", "alpha beta delta", "A", "B", true, true);
    }

    /** Regression: the default client sent an h2c upgrade, and Uvicorn dropped the body. */
    @Test
    void sendsHttp11WithoutUpgradeAndWithTheBody() {
        Map<String, Object> result = compare();

        assertEquals("HTTP/1.1", protocol);
        assertTrue(headers.keySet().stream().noneMatch(h -> h.equalsIgnoreCase("Upgrade") || h.equalsIgnoreCase("HTTP2-Settings")),
                "Headers: " + headers.keySet());
        assertTrue(body.contains("\"text_a\":\"alpha beta gamma\""), body);
        assertEquals(42.0, result.get("similarity_percentage"));
        assertFalse(result.containsKey("degraded"));
    }

    @Test
    void sendsFilesAsMultipart() {
        answerBody = "{\"metadata\":{},\"text\":\"extracted\"}";

        assertEquals("extracted", client.extractText("a b.pdf", "%PDF-raw".getBytes(StandardCharsets.UTF_8)).text());
        assertTrue(headers.get("Content-type").getFirst().startsWith("multipart/form-data"));
        assertTrue(body.contains("name=\"file\"") && body.contains("a b.pdf") && body.contains("%PDF-raw"), body);

        answerBody = "{\"metadata\":{\"ocr_required\":true},\"text\":\"\"}";
        assertTrue(client.extractText("scan.pdf", new byte[]{1}).ocrRequired());

        answerStatus = 422;
        answerBody = "{\"detail\":\"The file is password-protected.\"}";
        assertEquals("The file is password-protected.", assertThrows(AiEngineException.Rejected.class,
                () -> client.extractText("a.pdf", new byte[]{1})).getEngineDetail());
    }

    @Test
    void serverErrorGivesADegradedComparison() {
        answerStatus = 500;
        Map<String, Object> result = compare();

        assertEquals(true, result.get("degraded"));
        assertTrue(result.get("degradedReason").toString().contains("500"));
        assertEquals(50.0, result.get("similarity_percentage")); // 2 shared words of 4
        assertFalse(result.containsKey("shared_fingerprints_count"));
    }

    @Test
    void clientErrorIsNotHiddenByTheFallback() {
        answerStatus = 422;
        answerBody = "{\"detail\":[{\"msg\":\"Field required\"}]}";
        AiEngineException.Rejected ex = assertThrows(AiEngineException.Rejected.class, this::compare);

        assertEquals(422, ex.getStatusCode().value());
        assertTrue(ex.getReason().contains("Field required"));

        answerStatus = 404;
        assertEquals(502, assertThrows(AiEngineException.Rejected.class, this::compare).getStatusCode().value());
    }

    @Test
    void forensicsHasNoFallback() {
        server.stop(0);

        assertEquals(503, assertThrows(AiEngineException.Unavailable.class, () -> client.detectAiForensics("text")).getStatusCode().value());
        assertEquals(true, compare().get("degraded"));
        Map<String, Object> ast = client.detectCodeAst("a = 1", "a = 1", "python");
        assertEquals(true, ast.get("degraded"));
        assertNull(ast.get("ast_equivalence_percentage"), "Word overlap is not a syntax tree result");
        assertFalse(client.isUp());
    }

    @Test
    void healthFollowsTheEngine() {
        assertTrue(client.isUp());
        answerStatus = 500;
        assertFalse(client.isUp());
    }

    @Test
    void addsASchemeToABareHost() {
        assertEquals("http://localhost:8000", AiEngineClient.normaliseUrl("http://localhost:8000/", false));
        assertEquals("http://localhost:8000", AiEngineClient.normaliseUrl("localhost:8000", false));
        assertEquals("http://localhost:8000", AiEngineClient.normaliseUrl(" ", true));
        assertEquals("http://engine:10000", AiEngineClient.normaliseUrl("engine:10000", true));
        assertEquals("https://engine.onrender.com", AiEngineClient.normaliseUrl("engine.onrender.com", true));
        assertEquals("https://veritas-ai-engine.onrender.com", AiEngineClient.normaliseUrl("veritas-ai-engine", true));
        assertEquals("http://ai-engine", AiEngineClient.normaliseUrl("ai-engine", false));
    }
}
