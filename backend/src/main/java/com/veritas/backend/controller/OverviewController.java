package com.veritas.backend.controller;

import com.veritas.backend.auth.AuthInterceptor;
import com.veritas.backend.auth.PublicAccess;
import com.veritas.backend.model.User;
import com.veritas.backend.service.AiEngineClient;
import com.veritas.backend.service.AnalyticsService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RestController;

import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.SQLException;

/** Statistics and service status. */
@RestController
public class OverviewController {

    private static final Logger log = LoggerFactory.getLogger(OverviewController.class);

    public record DatabaseStatus(String status, String engine) {}
    public record SystemStatus(String gateway, String aiEngine, DatabaseStatus database, boolean demoEnabled) {}

    private final AnalyticsService analyticsService;
    private final AiEngineClient aiEngineClient;
    private final DataSource dataSource;
    private final boolean demoEnabled;

    public OverviewController(AnalyticsService analyticsService, AiEngineClient aiEngineClient, DataSource dataSource,
                              @Value("${veritas.demo.enabled:false}") boolean demoEnabled) {
        this.analyticsService = analyticsService;
        this.aiEngineClient = aiEngineClient;
        this.dataSource = dataSource;
        this.demoEnabled = demoEnabled;
    }

    @GetMapping("/api/analytics/overview")
    @PublicAccess
    public AnalyticsService.Overview overview(@RequestAttribute(value = AuthInterceptor.USER, required = false) User user) {
        return analyticsService.overview(user);
    }

    @GetMapping("/api/system/status")
    @PublicAccess
    public SystemStatus status() {
        return new SystemStatus("UP", aiEngineClient.isUp() ? "UP" : "DOWN", database(), demoEnabled);
    }

    private DatabaseStatus database() {
        try (Connection connection = dataSource.getConnection()) {
            return new DatabaseStatus(connection.isValid(2) ? "UP" : "DOWN", connection.getMetaData().getDatabaseProductName());
        } catch (SQLException ex) {
            log.warn("Database check failed: {}", ex.getMessage());
            return new DatabaseStatus("DOWN", null);
        }
    }
}
