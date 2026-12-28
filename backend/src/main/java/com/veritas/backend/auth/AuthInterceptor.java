package com.veritas.backend.auth;

import com.veritas.backend.model.User;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.HandlerInterceptor;

import java.util.Arrays;

/** Enforces {@link RequireRole} and {@link PublicAccess}. A known user becomes the request attribute USER. */
@Component
public class AuthInterceptor implements HandlerInterceptor {

    public static final String USER = "veritas.user";

    private final AuthService authService;

    public AuthInterceptor(AuthService authService) {
        this.authService = authService;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if (HttpMethod.OPTIONS.matches(request.getMethod()) || !(handler instanceof HandlerMethod method)) return true;
        RequireRole rule = method.getMethodAnnotation(RequireRole.class);
        PublicAccess open = method.getMethodAnnotation(PublicAccess.class);
        String token = bearerToken(request);
        User user = authService.authenticate(token).orElse(null);
        if (user != null) request.setAttribute(USER, user);

        if (rule == null && open == null) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "This function has no access rule.");
        }
        if (user == null && (rule != null || (open.rejectInvalidToken() && token != null))) {
            response.setHeader(HttpHeaders.WWW_AUTHENTICATE, "Bearer");
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Log in to use this function.");
        }
        if (rule != null && rule.value().length > 0 && !Arrays.asList(rule.value()).contains(user.getRole())) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Your role does not permit this function.");
        }
        return true;
    }

    /** Returns null when the request has no bearer token. */
    public static String bearerToken(HttpServletRequest request) {
        String header = request.getHeader(HttpHeaders.AUTHORIZATION);
        return header != null && header.regionMatches(true, 0, "Bearer ", 0, 7) ? header.substring(7).trim() : null;
    }
}
