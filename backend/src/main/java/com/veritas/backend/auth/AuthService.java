package com.veritas.backend.auth;

import com.veritas.backend.model.Role;
import com.veritas.backend.model.User;
import com.veritas.backend.model.UserSession;
import com.veritas.backend.repository.UserRepository;
import com.veritas.backend.repository.UserSessionRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Optional;
import java.util.regex.Pattern;

/** Accounts and bearer-token sessions. The plain token leaves this class once, in the login answer. */
@Service
public class AuthService {

    private static final Duration SESSION_LIFETIME = Duration.ofHours(12);
    private static final int MIN_PASSWORD = 8;
    private static final int MAX_PASSWORD = 200;
    private static final Pattern EMAIL = Pattern.compile("[^\\s@]+@[^\\s@]+\\.[^\\s@]+");

    public record RegisterRequest(String name, String email, String password, String role, String institution, String facultyCode) {
        @Override
        public String toString() { return "RegisterRequest[email=" + email + "]"; }
    }

    public record LoginRequest(String email, String password) {
        @Override
        public String toString() { return "LoginRequest[email=" + email + "]"; }
    }

    public record UserView(Long id, String name, String email, Role role, String institution, boolean demo) {
        public static UserView of(User user) {
            return new UserView(user.getId(), user.getName(), user.getEmail(), user.getRole(), user.getInstitution(), user.isDemo());
        }
    }

    public record SessionView(String token, Instant expiresAt, UserView user) {
        @Override
        public String toString() { return "SessionView[user=" + user.id() + "]"; }
    }

    private static final String DEMO_DOMAIN = "@veritas.example";

    private final UserRepository users;
    private final UserSessionRepository sessions;
    private final PasswordHasher passwords;
    private final LoginThrottle throttle;
    private final String facultyCode;
    private final boolean demoEnabled;
    private final SecureRandom random = new SecureRandom();

    public AuthService(UserRepository users, UserSessionRepository sessions, PasswordHasher passwords, LoginThrottle throttle,
                       @Value("${veritas.auth.faculty-code:}") String facultyCode,
                       @Value("${veritas.demo.enabled:false}") boolean demoEnabled) {
        this.users = users;
        this.sessions = sessions;
        this.passwords = passwords;
        this.throttle = throttle;
        this.facultyCode = facultyCode.trim();
        this.demoEnabled = demoEnabled;
    }

    public SessionView register(RegisterRequest request, String clientAddress) {
        String name = trimmed(request.name());
        String email = normaliseEmail(request.email());
        String institution = trimmed(request.institution());
        String password = request.password() == null ? "" : request.password();
        if (name.isEmpty() || name.length() > 120) throw badRequest("Enter a name of 1 to 120 characters.");
        if (email.length() > 254 || !EMAIL.matcher(email).matches()) throw badRequest("Enter a valid email address.");
        // A demo login finds its account by email, so no person can own such an email.
        if (email.startsWith("demo.") && email.endsWith(DEMO_DOMAIN)) throw badRequest("This email is for a demo account.");
        if (password.length() < MIN_PASSWORD) throw badRequest("The password needs at least " + MIN_PASSWORD + " characters.");
        if (password.length() > MAX_PASSWORD) throw badRequest("The password can have at most " + MAX_PASSWORD + " characters.");
        if (institution.length() > 200) throw badRequest("The institution name can have at most 200 characters.");

        Role role = parseRole(request.role());
        if (role != Role.STUDENT) checkFacultyCode(request.facultyCode(), clientAddress);
        if (users.findByEmail(email).isPresent()) throw duplicateEmail();

        User user = new User(name, email, passwords.hash(password), role, institution.isEmpty() ? null : institution, false);
        try {
            return openSession(users.saveAndFlush(user));
        } catch (DataIntegrityViolationException raced) {
            throw duplicateEmail();
        }
    }

    public SessionView login(LoginRequest request, String clientAddress) {
        String email = normaliseEmail(request.email());
        String password = request.password() == null ? "" : request.password();
        if (email.length() > 254 || password.length() > MAX_PASSWORD) throw badCredentials();

        String key = "login|" + email + "|" + clientAddress;
        throttle.attempt(key);
        User user = users.findByEmail(email).orElse(null);
        if (!passwords.matches(password, user == null ? null : user.getPasswordHash())) throw badCredentials();
        throttle.succeeded(key);
        return openSession(user);
    }

    public SessionView demo(String type) {
        if (!demoEnabled) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Demo access is off on this server.");
        return openSession(demoUser(parseRole(type)));
    }

    /** The shared demo account of this role. The first call creates it. */
    public User demoUser(Role role) {
        String label = role.name().charAt(0) + role.name().substring(1).toLowerCase(Locale.ROOT);
        String email = "demo." + role.name().toLowerCase(Locale.ROOT) + DEMO_DOMAIN;
        return users.findByEmail(email).orElseGet(() -> createDemoUser("Demo " + label, email, role));
    }

    private User createDemoUser(String name, String email, Role role) {
        try {
            return users.saveAndFlush(new User(name, email, null, role, "Demo institution", true));
        } catch (DataIntegrityViolationException raced) {
            return users.findByEmail(email).orElseThrow(() -> raced);
        }
    }

    public Optional<User> authenticate(String token) {
        if (token == null || token.isEmpty() || token.length() > 200) return Optional.empty();
        return sessions.findByTokenHash(sha256(token))
                .filter(session -> session.getExpiresAt().isAfter(Instant.now()))
                .flatMap(session -> users.findById(session.getUserId()))
                .filter(user -> demoEnabled || !user.isDemo());
    }

    public void logout(String token) {
        if (token != null) sessions.deleteToken(sha256(token));
    }

    private SessionView openSession(User user) {
        sessions.deleteExpired(Instant.now());
        byte[] bytes = new byte[32];
        random.nextBytes(bytes);
        String token = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
        Instant expiresAt = Instant.now().plus(SESSION_LIFETIME).truncatedTo(ChronoUnit.SECONDS);
        sessions.save(new UserSession(sha256(token), user.getId(), expiresAt));
        return new SessionView(token, expiresAt, UserView.of(user));
    }

    private void checkFacultyCode(String code, String clientAddress) {
        if (facultyCode.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,
                    "Faculty and auditor registration is off. The administrator must set veritas.auth.faculty-code.");
        }
        String key = "faculty-code|" + clientAddress;
        throttle.attempt(key);
        byte[] given = trimmed(code).getBytes(StandardCharsets.UTF_8);
        if (!MessageDigest.isEqual(given, facultyCode.getBytes(StandardCharsets.UTF_8))) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "The faculty code is not correct.");
        }
        throttle.succeeded(key);
    }

    private static Role parseRole(String value) {
        String role = trimmed(value).toUpperCase(Locale.ROOT);
        if (role.isEmpty()) return Role.STUDENT;
        try {
            return Role.valueOf(role);
        } catch (IllegalArgumentException unknown) {
            throw badRequest("The role must be student, faculty, or auditor.");
        }
    }

    private static String normaliseEmail(String email) {
        return trimmed(email).toLowerCase(Locale.ROOT);
    }

    private static String trimmed(String value) {
        return value == null ? "" : value.trim();
    }

    private static String sha256(String token) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(token.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 is not available", e);
        }
    }

    private static ResponseStatusException badRequest(String detail) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, detail);
    }

    private static ResponseStatusException badCredentials() {
        return new ResponseStatusException(HttpStatus.UNAUTHORIZED, "The email or the password is not correct.");
    }

    private static ResponseStatusException duplicateEmail() {
        return new ResponseStatusException(HttpStatus.CONFLICT, "An account with this email exists already.");
    }
}
