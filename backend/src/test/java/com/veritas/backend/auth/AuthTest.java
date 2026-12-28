package com.veritas.backend.auth;

import com.jayway.jsonpath.JsonPath;
import com.veritas.backend.IntegrationTest;
import com.veritas.backend.exception.TooManyAttemptsException;
import com.veritas.backend.repository.UserRepository;
import com.veritas.backend.repository.UserSessionRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;

import java.time.*;
import java.util.List;
import java.util.UUID;

import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class AuthTest extends IntegrationTest {

    @Autowired private UserRepository users;
    @Autowired private UserSessionRepository sessions;
    @Autowired private PasswordHasher hasher;
    @Autowired private JdbcTemplate jdbc;

    private static String uniqueEmail() {
        return "u" + UUID.randomUUID().toString().substring(0, 8) + "@Test.example";
    }

    private static String registration(String email, String password, String role, String code) {
        return "{\"name\":\"Asha Rao\",\"email\":\"" + email + "\",\"password\":\"" + password + "\",\"role\":\"" + role
                + "\",\"institution\":\"Test University\",\"facultyCode\":\"" + code + "\"}";
    }

    private static String login(String email, String password) {
        return "{\"email\":\"" + email + "\",\"password\":\"" + password + "\"}";
    }

    @Test
    void registerLoginMeLogout() throws Exception {
        String email = uniqueEmail();
        mvc.perform(json(post("/api/auth/register"), registration(email, "correct horse", "STUDENT", "")))
                .andExpect(status().isOk())
                .andExpect(header().string(HttpHeaders.CACHE_CONTROL, "no-store"))
                .andExpect(jsonPath("$.token", hasLength(43)))
                .andExpect(jsonPath("$.user.email", is(email.toLowerCase())))
                .andExpect(jsonPath("$.user.role", is("STUDENT")))
                .andExpect(jsonPath("$.user.demo", is(false)))
                .andExpect(content().string(not(containsString("$310000"))))
                .andExpect(content().string(not(containsString("assword"))));
        mvc.perform(json(post("/api/auth/register"), registration(email, "correct horse", "STUDENT", "")))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.detail", containsString("exists")));

        String body = mvc.perform(json(post("/api/auth/login"), login(email, "correct horse")))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String token = JsonPath.read(body, "$.token");
        Duration life = Duration.between(Instant.now(), Instant.parse(JsonPath.read(body, "$.expiresAt")));
        assertTrue(life.toMinutes() >= 718 && life.toMinutes() <= 720);

        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.name", is("Asha Rao")));
        assertEquals(0, jdbc.queryForObject("select count(*) from veritas_sessions where token_hash = ?", Integer.class, token));

        mvc.perform(post("/api/auth/logout").header("Authorization", "Bearer " + token)).andExpect(status().isNoContent());
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + token)).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/auth/logout")).andExpect(status().isNoContent());
    }

    @Test
    void wrongCredentialsGiveTheSameAnswerAndAreThrottled() throws Exception {
        String email = uniqueEmail();
        mvc.perform(json(post("/api/auth/register"), registration(email, "correct horse", "STUDENT", ""))).andExpect(status().isOk());
        mvc.perform(json(post("/api/auth/login"), login("nobody@test.example", "correct horse")))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.detail", is("The email or the password is not correct.")));
        for (int i = 0; i < LoginThrottle.MAX_FAILURES; i++) {
            mvc.perform(json(post("/api/auth/login"), login(email, "wrong password")))
                    .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.detail", is("The email or the password is not correct.")));
        }
        mvc.perform(json(post("/api/auth/login"), login(email, "correct horse")))
                .andExpect(status().isTooManyRequests()).andExpect(header().exists("Retry-After"));
    }

    @Test
    void registrationChecksInput() throws Exception {
        for (String body : List.of(
                registration("not-an-email", "correct horse", "STUDENT", ""),
                registration(uniqueEmail(), "short12", "STUDENT", ""),
                registration(uniqueEmail(), "correct horse", "ADMIN", ""),
                registration("demo.student@Veritas.example", "correct horse", "STUDENT", ""),
                "{}")) {
            mvc.perform(json(post("/api/auth/register"), body)).andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").exists());
        }
        mvc.perform(json(post("/api/auth/register"), registration(uniqueEmail(), "correct horse", "FACULTY", "wrong")))
                .andExpect(status().isForbidden());
        mvc.perform(json(post("/api/auth/register"), registration(uniqueEmail(), "correct horse", "FACULTY", "test-faculty-code")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.user.role", is("FACULTY")));
    }

    @Test
    void blankFacultyCodeAndDisabledDemoCloseBothPaths() throws Exception {
        AuthService closed = new AuthService(users, sessions, hasher, new LoginThrottle(), " ", false);
        ResponseStatusException register = assertThrows(ResponseStatusException.class, () -> closed.register(
                new AuthService.RegisterRequest("A", uniqueEmail(), "correct horse", "AUDITOR", null, ""), "local"));
        assertEquals(403, register.getStatusCode().value());
        assertTrue(register.getReason().contains("veritas.auth.faculty-code"));
        assertEquals(404, assertThrows(ResponseStatusException.class, () -> closed.demo("faculty")).getStatusCode().value());

        String demoToken = demoBearer("faculty").substring(7);
        assertTrue(closed.authenticate(demoToken).isEmpty(), "Old demo sessions stop when demo access is off");
    }

    @Test
    void demoAccountHasNoPassword() throws Exception {
        demoBearer("auditor");
        mvc.perform(json(post("/api/auth/login"), login("demo.auditor@veritas.example", "anything at all")))
                .andExpect(status().isUnauthorized());
        assertNull(users.findByEmail("demo.auditor@veritas.example").orElseThrow().getPasswordHash());
        mvc.perform(json(post("/api/auth/demo"), "{\"type\":\"root\"}")).andExpect(status().isBadRequest());
    }

    @Test
    void staffEndpointsNeedAStaffToken() throws Exception {
        String student = bearer("student");
        String faculty = bearer("faculty");
        for (var path : List.of("/api/classrooms", "/api/classrooms/1/assignments", "/api/classrooms/assignments/1/rubrics",
                "/api/classrooms/assignments/1/evaluate", "/api/submissions/1/reviews", "/api/submissions/1/erase")) {
            mvc.perform(json(post(path), "{}")).andExpect(status().isUnauthorized())
                    .andExpect(header().string("WWW-Authenticate", "Bearer")).andExpect(jsonPath("$.detail").exists());
            mvc.perform(json(post(path), "{}").header("Authorization", student)).andExpect(status().isForbidden());
        }
        mvc.perform(multipart("/api/classrooms/assignments/1/bulk")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/classrooms/assignments/1/export.csv")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/classrooms/assignments/1/export.csv").header("Authorization", student)).andExpect(status().isForbidden());
        mvc.perform(get("/api/classrooms/assignments/1/export.csv").header("Authorization", faculty)).andExpect(status().isOk());
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + "x".repeat(43))).andExpect(status().isUnauthorized());
        mvc.perform(options("/api/classrooms").header("Origin", "http://localhost:5173")
                .header("Access-Control-Request-Method", "POST").header("Access-Control-Request-Headers", "authorization"))
                .andExpect(status().isOk()).andExpect(header().exists("Access-Control-Allow-Origin"));
    }

    @Test
    void expiredSessionIsRejected() throws Exception {
        String token = demoBearer("faculty");
        jdbc.update("update veritas_sessions set expires_at = ? where id = (select max(id) from veritas_sessions)",
                OffsetDateTime.now(ZoneOffset.UTC).minusMinutes(1));
        mvc.perform(get("/api/auth/me").header("Authorization", token)).andExpect(status().isUnauthorized());
    }

    @Test
    void hashesAreSaltedAndUnknownAccountsCostTheSame() {
        String a = hasher.hash("correct horse");
        assertNotEquals(a, hasher.hash("correct horse"));
        assertTrue(Integer.parseInt(a.split("\\$")[0]) >= 210_000);
        assertTrue(hasher.matches("correct horse", a));
        assertFalse(hasher.matches("Correct horse", a));

        long start = System.nanoTime();
        assertFalse(hasher.matches("correct horse", null));
        long unknown = System.nanoTime() - start;
        assertTrue(unknown > 5_000_000, "An unknown account must run the same key derivation, took " + unknown + " ns");
    }

    @Test
    void throttleOpensAgainAfterTheWindow() {
        long[] now = {0};
        LoginThrottle throttle = new LoginThrottle(new Clock() {
            @Override public ZoneId getZone() { return ZoneOffset.UTC; }
            @Override public Clock withZone(ZoneId zone) { return this; }
            @Override public Instant instant() { return Instant.ofEpochMilli(now[0]); }
        });
        for (int i = 0; i < LoginThrottle.MAX_FAILURES; i++) throttle.attempt("k");
        assertThrows(TooManyAttemptsException.class, () -> throttle.attempt("k"));
        throttle.attempt("other");
        now[0] = LoginThrottle.WINDOW_MS;
        throttle.attempt("k");
    }
}
