package com.veritas.backend.controller;

import com.veritas.backend.auth.AuthInterceptor;
import com.veritas.backend.auth.AuthService;
import com.veritas.backend.auth.AuthService.*;
import com.veritas.backend.auth.PublicAccess;
import com.veritas.backend.auth.RequireRole;
import com.veritas.backend.model.User;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    public record DemoRequest(String type) {}

    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/register")
    @PublicAccess
    public ResponseEntity<SessionView> register(@RequestBody RegisterRequest body, HttpServletRequest request) {
        return noStore(authService.register(body, request.getRemoteAddr()));
    }

    @PostMapping("/login")
    @PublicAccess
    public ResponseEntity<SessionView> login(@RequestBody LoginRequest body, HttpServletRequest request) {
        return noStore(authService.login(body, request.getRemoteAddr()));
    }

    @PostMapping("/demo")
    @PublicAccess
    public ResponseEntity<SessionView> demo(@RequestBody DemoRequest body) {
        return noStore(authService.demo(body.type()));
    }

    @GetMapping("/me")
    @RequireRole
    public UserView me(@RequestAttribute(AuthInterceptor.USER) User user) {
        return UserView.of(user);
    }

    /** Always answers 204. A second logout is not an error. */
    @PostMapping("/logout")
    @PublicAccess
    public ResponseEntity<Void> logout(HttpServletRequest request) {
        authService.logout(AuthInterceptor.bearerToken(request));
        return ResponseEntity.noContent().build();
    }

    private static ResponseEntity<SessionView> noStore(SessionView session) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(session);
    }
}
