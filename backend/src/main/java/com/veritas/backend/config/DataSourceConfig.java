package com.veritas.backend.config;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.core.env.Environment;

import javax.sql.DataSource;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.util.Arrays;

/**
 * Selects the database:
 * 1. DATABASE_URL (Render) or SPRING_DATASOURCE_URL.
 * 2. VERITAS_DB_URL, VERITAS_DB_USER, and VERITAS_DB_PASSWORD. The password has no default.
 * 3. In-memory H2, in development only. The prod profile stops instead, so that no data is lost.
 */
@Configuration
public class DataSourceConfig {

    private static final Logger log = LoggerFactory.getLogger(DataSourceConfig.class);
    private static final String DEFAULT_URL = "jdbc:postgresql://localhost:2157/veritasdb";

    private final Environment environment;

    public DataSourceConfig(Environment environment) {
        this.environment = environment;
    }

    @Bean
    @Primary
    public DataSource dataSource() {
        boolean isProdProfile = Arrays.asList(environment.getActiveProfiles()).contains("prod") ||
                "prod".equalsIgnoreCase(setting("SPRING_PROFILES_ACTIVE", ""));

        // Tests set this property, so they never write to a developer database.
        if (!isProdProfile && "h2".equalsIgnoreCase(environment.getProperty("veritas.database.mode"))) {
            return embeddedH2();
        }

        String cloudUrl = setting("DATABASE_URL", setting("SPRING_DATASOURCE_URL", ""));
        if (!cloudUrl.isEmpty()) {
            log.info("Database: PostgreSQL from DATABASE_URL");
            return postgres(cloudUrl, setting("SPRING_DATASOURCE_USERNAME", null), setting("SPRING_DATASOURCE_PASSWORD", null), 10_000);
        }

        String problem;
        String password = setting("VERITAS_DB_PASSWORD", "");
        if (password.isEmpty()) {
            problem = "VERITAS_DB_PASSWORD is not set";
        } else {
            String url = setting("VERITAS_DB_URL", DEFAULT_URL);
            URI address = parse(url);
            if (isReachable(address)) {
                log.info("Database: PostgreSQL at {}:{}", address.getHost(), port(address));
                return postgres(url, setting("VERITAS_DB_USER", "postgres"), password, 3_000);
            }
            problem = "PostgreSQL does not answer at " + address.getHost() + ":" + port(address);
        }

        if (isProdProfile) {
            throw new IllegalStateException("The prod profile needs PostgreSQL, but " + problem
                    + ". Set DATABASE_URL, or VERITAS_DB_URL, VERITAS_DB_USER, and VERITAS_DB_PASSWORD.");
        }
        log.warn("Database: in-memory H2, because {}. A restart removes all data.", problem);
        return embeddedH2();
    }

    private String setting(String name, String whenBlank) {
        String value = environment.getProperty(name);
        return value == null || value.isBlank() ? whenBlank : value.trim();
    }

    /** User data in the URL has priority over the given user and password. */
    private static DataSource postgres(String url, String user, String password, int timeoutMs) {
        URI address = parse(url);
        HikariConfig config = new HikariConfig();
        String query = address.getRawQuery() == null ? "" : "?" + address.getRawQuery();
        config.setJdbcUrl("jdbc:postgresql://" + address.getHost() + ":" + port(address) + address.getRawPath() + query);
        String userInfo = address.getUserInfo();
        if (userInfo != null && userInfo.contains(":")) {
            String[] parts = userInfo.split(":", 2);
            user = parts[0];
            password = parts[1];
        }
        if (user != null) config.setUsername(user);
        if (password != null) config.setPassword(password);
        config.setDriverClassName("org.postgresql.Driver");
        config.setPoolName("VeritasPostgreSqlPool");
        config.setConnectionTimeout(timeoutMs);
        config.setMaximumPoolSize(4);
        config.setMinimumIdle(1);
        return new HikariDataSource(config);
    }

    private static URI parse(String url) {
        URI address;
        try {
            address = URI.create(url.startsWith("jdbc:") ? url.substring(5) : url);
        } catch (IllegalArgumentException ex) {
            // The original message quotes the URL, and the URL can hold a password.
            throw new IllegalStateException("The database URL is not valid.");
        }
        if (address.getHost() == null) throw new IllegalStateException("The database URL has no host.");
        return address;
    }

    private static int port(URI address) {
        return address.getPort() > 0 ? address.getPort() : 5432;
    }

    private static DataSource embeddedH2() {
        HikariConfig config = new HikariConfig();
        config.setJdbcUrl("jdbc:h2:mem:veritasdb;DB_CLOSE_DELAY=-1;DB_CLOSE_ON_EXIT=FALSE;MODE=PostgreSQL");
        config.setUsername("sa");
        config.setPassword("");
        config.setDriverClassName("org.h2.Driver");
        config.setPoolName("VeritasH2FallbackPool");
        config.setConnectionTimeout(3000);
        config.setMaximumPoolSize(5);
        config.setMinimumIdle(1);
        return new HikariDataSource(config);
    }

    private static boolean isReachable(URI address) {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress(address.getHost(), port(address)), 500);
            return true;
        } catch (IOException ex) {
            return false;
        }
    }
}
