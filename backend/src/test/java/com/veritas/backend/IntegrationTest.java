package com.veritas.backend;

import com.jayway.jsonpath.JsonPath;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.Submission;
import com.veritas.backend.service.ClassroomService;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** All integration tests extend this class, so they share one Spring context. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
public abstract class IntegrationTest {

    @Autowired
    private WebApplicationContext context;
    @Autowired
    protected ClassroomService classroomService;

    protected MockMvc mvc;

    @BeforeEach
    void buildMockMvc() {
        mvc = MockMvcBuilders.webAppContextSetup(context).build();
    }

    protected static MockHttpServletRequestBuilder json(MockHttpServletRequestBuilder request, String body) {
        return request.contentType(MediaType.APPLICATION_JSON).content(body);
    }

    private static final Map<String, String> TOKENS = new ConcurrentHashMap<>();

    /** The Authorization header value of a real account with this role. All tests share it, because a registration is slow. */
    protected String bearer(String role) throws Exception {
        String known = TOKENS.get(role);
        if (known != null) return known;
        String body = mvc.perform(json(post("/api/auth/register"), "{\"name\":\"Real " + role + "\",\"email\":\"real." + role
                        + "@test.example\",\"password\":\"correct horse\",\"role\":\"" + role + "\",\"facultyCode\":\"test-faculty-code\"}"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        TOKENS.put(role, "Bearer " + JsonPath.read(body, "$.token"));
        return TOKENS.get(role);
    }

    /** The Authorization header value of a new demo session. */
    protected String demoBearer(String type) throws Exception {
        String body = mvc.perform(json(post("/api/auth/demo"), "{\"type\":\"" + type + "\"}"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        return "Bearer " + JsonPath.read(body, "$.token");
    }

    protected Assignment newAssignment() {
        Long classroomId = classroomService.createClassroom("Test class", "CS", "Teacher", null, false).getId();
        return classroomService.createAssignment(classroomId, "Test assignment", "", "", 100.0, null);
    }

    protected Submission submit(Assignment assignment, String name, String text) {
        return classroomService.submitAssignment(assignment.getId(), name, name.toLowerCase().replace(' ', '.') + "@test.example", "work.txt", text, null);
    }
}
