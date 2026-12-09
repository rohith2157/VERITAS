package com.veritas.backend.auth;

import com.veritas.backend.IntegrationTest;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Submission;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpMethod;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.request.AbstractMockHttpServletRequestBuilder;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerMapping;

import java.util.*;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.request;

/**
 * Calls every endpoint as four callers, on data of real people that none of the students submitted.
 * A new endpoint fails this test until it has an access annotation and a line in the table.
 */
class AccessMatrixTest extends IntegrationTest {

    private static final String NAME = "Marker Zebulon";
    private static final String TEXT = "Marker quagga wombat numbat bilby text of a real student.";

    /** Method and path: the expected status for anonymous, student, demo faculty, and real faculty. */
    private static final Map<String, int[]> EXPECTED = new TreeMap<>();

    private static void expect(String endpoint, int anonymous, int student, int demoFaculty, int realFaculty) {
        EXPECTED.put(endpoint, new int[]{anonymous, student, demoFaculty, realFaculty});
    }

    static {
        expect("GET /api/classrooms", 200, 200, 200, 200);
        expect("GET /api/classrooms/{id}", 200, 200, 200, 200);
        expect("GET /api/classrooms/{id}/assignments", 200, 200, 200, 200);
        expect("GET /api/classrooms/assignments/{assignmentId}", 200, 200, 200, 200);
        expect("GET /api/analytics/overview", 200, 200, 200, 200);
        expect("GET /api/system/status", 200, 200, 200, 200);
        expect("GET /api/studio/health", 200, 200, 200, 200);
        expect("GET /api/studio/system-metrics", 200, 200, 200, 200);
        expect("POST /api/studio/compare-1to1", 200, 200, 200, 200);
        expect("POST /api/studio/cohort-matrix", 200, 200, 200, 200);
        expect("POST /api/studio/ai-forensics", 503, 503, 503, 503);
        expect("POST /api/studio/code-ast", 200, 200, 200, 200);
        expect("POST /api/classrooms/ugc2018/evaluate", 200, 200, 200, 200);
        expect("POST /api/classrooms/ledger/merkle/verify", 200, 200, 200, 200);
        expect("POST /api/classrooms/assignments/{assignmentId}/submit", 200, 200, 403, 200);

        expect("POST /api/auth/register", 400, 400, 400, 400);
        expect("POST /api/auth/login", 401, 401, 401, 401);
        expect("POST /api/auth/demo", 200, 200, 200, 200);
        expect("POST /api/auth/logout", 204, 204, 204, 204);
        expect("GET /api/auth/me", 401, 200, 200, 200);

        expect("GET /api/classrooms/assignments/{assignmentId}/submissions", 401, 200, 200, 200);
        expect("GET /api/classrooms/ledger/blocks", 401, 200, 200, 200);
        expect("GET /api/graph/nodes", 401, 200, 200, 200);
        expect("GET /api/graph/collusion-chains", 401, 200, 200, 200);
        expect("GET /api/submissions/{id}/reviews", 401, 404, 404, 200);
        expect("GET /api/classrooms/submissions/{submissionId}/ledger", 401, 404, 404, 200);
        expect("GET /api/classrooms/submissions/{submissionId}/verify", 401, 404, 404, 200);
        expect("GET /api/classrooms/submissions/{submissionId}/merkle", 401, 404, 404, 200);
        expect("GET /api/classrooms/assignments/{assignmentId}/submissions/{submissionId}/certificate", 401, 404, 404, 200);
        expect("GET /api/classrooms/assignments/{assignmentId}/export.csv", 401, 403, 200, 200);

        expect("POST /api/classrooms", 401, 403, 200, 200);
        expect("POST /api/classrooms/{id}/assignments", 401, 403, 403, 200);
        expect("POST /api/classrooms/assignments/{assignmentId}/rubrics", 401, 403, 403, 200);
        expect("POST /api/classrooms/assignments/{assignmentId}/bulk", 401, 403, 403, 400); // 400: the file is not a ZIP.
        expect("POST /api/classrooms/assignments/{assignmentId}/evaluate", 401, 403, 403, 200);
        expect("POST /api/submissions/{id}/reviews", 401, 403, 403, 200);
        expect("POST /api/submissions/{id}/erase", 401, 403, 403, 200);
    }

    /** One body has the fields of all endpoints. */
    private static final String BODY = """
            {"name":"Matrix class","title":"Matrix","studentName":"Own Row","rawText":"own text","decision":"NEEDS_INFO","type":"student",
             "text":"one two three","code_a":"x = 1","code_b":"y = 1","text_a":"one two three","text_b":"one two four","similarityScore":20,
             "documents":[{"id":"1","name":"a","text":"one two three"},{"id":"2","name":"b","text":"one two four"}],
             "leafHash":"00","proof":[],"expectedRoot":"00","minSimilarity":10,"maxSimilarity":20,"markPenalty":1}""";

    @Autowired @Qualifier("requestMappingHandlerMapping") private RequestMappingHandlerMapping mappings;
    @Autowired private AuthInterceptor interceptor;

    private Map<String, HandlerMethod> endpoints() {
        Map<String, HandlerMethod> result = new TreeMap<>();
        mappings.getHandlerMethods().forEach((info, handler) -> {
            if (!handler.getBeanType().getName().startsWith("com.veritas.")) return;
            assertFalse(info.getMethodsCondition().getMethods().isEmpty(), handler + " accepts every HTTP method");
            for (var method : info.getMethodsCondition().getMethods()) {
                for (String path : info.getPatternValues()) result.put(method + " " + path, handler);
            }
        });
        return result;
    }

    @Test
    void everyEndpointDeclaresItsAccessRule() {
        Map<String, HandlerMethod> endpoints = endpoints();
        endpoints.forEach((endpoint, handler) -> {
            assertTrue(endpoint.contains(" /api/"), endpoint + " is outside the interceptor path");
            assertTrue(handler.hasMethodAnnotation(RequireRole.class) ^ handler.hasMethodAnnotation(PublicAccess.class),
                    endpoint + " needs @RequireRole or @PublicAccess");
        });
        assertEquals(EXPECTED.keySet(), endpoints.keySet(), "Add each new endpoint to the table");
    }

    @SuppressWarnings("unused")
    public void undeclared() {}

    @Test
    void anEndpointWithoutARuleIsClosed() throws Exception {
        HandlerMethod handler = new HandlerMethod(this, "undeclared");
        ResponseStatusException ex = assertThrows(ResponseStatusException.class,
                () -> interceptor.preHandle(new MockHttpServletRequest(), new MockHttpServletResponse(), handler));
        assertEquals(403, ex.getStatusCode().value());
    }

    @Test
    void eachCallerGetsTheExpectedStatusAndNoDataOfOthers() throws Exception {
        String[] callers = {"anonymous", "student", "demo faculty", "real faculty"};
        List<String> failures = new ArrayList<>();
        for (var row : EXPECTED.entrySet()) {
            for (int i = 0; i < callers.length; i++) {
                // New data for each call, because some endpoints change it.
                Assignment assignment = newAssignment();
                Submission submission = submit(assignment, NAME, TEXT);
                submit(assignment, NAME + " Two", TEXT);
                if (!row.getKey().endsWith("/evaluate")) evaluate(assignment);

                var response = mvc.perform(call(row.getKey(), i, assignment, submission)).andReturn().getResponse();
                String body = response.getContentAsString();
                String label = row.getKey() + " as " + callers[i];
                if (response.getStatus() != row.getValue()[i]) {
                    failures.add(label + ": expected " + row.getValue()[i] + " but got " + response.getStatus() + " " + body);
                }
                if (i < 3 && body.toLowerCase(Locale.ROOT).contains("marker")) failures.add(label + ": shows data of another person");
            }
        }
        assertTrue(failures.isEmpty(), String.join("\n", failures));
    }

    private void evaluate(Assignment assignment) throws Exception {
        mvc.perform(call("POST /api/classrooms/assignments/{assignmentId}/evaluate", 3, assignment, null));
    }

    private AbstractMockHttpServletRequestBuilder<?> call(String endpoint, int caller, Assignment assignment, Submission submission) throws Exception {
        String[] parts = endpoint.split(" ");
        boolean ofSubmission = parts[1].startsWith("/api/submissions/");
        String path = parts[1].replace("{assignmentId}", "" + assignment.getId());
        if (submission != null) path = path.replace("{submissionId}", "" + submission.getId());
        path = path.replace("{id}", "" + (ofSubmission ? submission.getId() : assignment.getClassroomId()));

        AbstractMockHttpServletRequestBuilder<?> request;
        if (path.endsWith("/bulk")) {
            request = multipart(path).file(new MockMultipartFile("file", "a.zip", "application/zip", new byte[]{1}));
        } else {
            request = request(HttpMethod.valueOf(parts[0]), path);
            if (parts[0].equals("POST")) json((org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder) request, BODY);
        }
        // The logout call must not end the shared session of the other tests.
        String token = switch (caller) {
            case 0 -> null;
            case 1 -> path.endsWith("/logout") ? demoBearer("student") : bearer("student");
            case 2 -> demoBearer("faculty");
            default -> path.endsWith("/logout") ? demoBearer("auditor") : bearer("faculty");
        };
        if (token != null) request.header("Authorization", token);
        return request;
    }
}
