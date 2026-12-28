package com.veritas.backend.config;

import com.zaxxer.hikari.HikariDataSource;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

import java.net.InetAddress;
import java.net.ServerSocket;

import static org.junit.jupiter.api.Assertions.*;

class DataSourceConfigTest {

    private static String jdbcUrl(MockEnvironment environment) {
        try (HikariDataSource source = (HikariDataSource) new DataSourceConfig(environment).dataSource()) {
            return source.getJdbcUrl();
        }
    }

    @Test
    void developmentWithoutPasswordUsesH2() {
        assertTrue(jdbcUrl(new MockEnvironment()).startsWith("jdbc:h2:mem:"));
    }

    @Test
    void prodWithoutPasswordStops() {
        MockEnvironment prod = new MockEnvironment();
        prod.setActiveProfiles("prod");
        String message = assertThrows(IllegalStateException.class, () -> new DataSourceConfig(prod).dataSource()).getMessage();
        assertTrue(message.contains("VERITAS_DB_PASSWORD") && message.contains("DATABASE_URL"), message);
    }

    @Test
    void unreachableServerNeverShowsThePassword() throws Exception {
        int closedPort;
        try (ServerSocket socket = new ServerSocket(0, 1, InetAddress.getLoopbackAddress())) {
            closedPort = socket.getLocalPort();
        }
        MockEnvironment settings = new MockEnvironment()
                .withProperty("VERITAS_DB_URL", "jdbc:postgresql://127.0.0.1:" + closedPort + "/veritasdb")
                .withProperty("VERITAS_DB_PASSWORD", "example-value");
        assertTrue(jdbcUrl(settings).startsWith("jdbc:h2:mem:"));
        settings.setActiveProfiles("prod");
        String message = assertThrows(IllegalStateException.class, () -> new DataSourceConfig(settings).dataSource()).getMessage();
        assertTrue(message.contains("127.0.0.1:" + closedPort), message);
        assertFalse(message.contains("example-value"), message);

        MockEnvironment broken = new MockEnvironment().withProperty("DATABASE_URL", "postgres://user:example value@host/db");
        IllegalStateException ex = assertThrows(IllegalStateException.class, () -> new DataSourceConfig(broken).dataSource());
        assertFalse(ex.toString().contains("example value"));
        assertNull(ex.getCause());
    }
}
