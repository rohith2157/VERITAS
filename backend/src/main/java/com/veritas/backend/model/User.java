package com.veritas.backend.model;

import jakarta.persistence.*;
import java.time.Instant;

/**
 * An account. The table is not named "users" because older PostgreSQL
 * databases can hold an incompatible "users" table from schema-postgresql.sql.
 * Controllers never return this entity. It holds the password hash.
 */
@Entity
@Table(name = "veritas_users")
public class User {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private String name;

    /** Always lower case. */
    @Column(nullable = false, unique = true)
    private String email;

    /** Null for demo accounts. They cannot log in with a password. */
    private String passwordHash;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private Role role;

    private String institution;

    private Boolean demo;

    private Instant createdAt;

    public User() {}

    public User(String name, String email, String passwordHash, Role role, String institution, boolean demo) {
        this.name = name;
        this.email = email;
        this.passwordHash = passwordHash;
        this.role = role;
        this.institution = institution;
        this.demo = demo;
        this.createdAt = Instant.now();
    }

    public Long getId() { return id; }
    public String getName() { return name; }
    public String getEmail() { return email; }
    public String getPasswordHash() { return passwordHash; }
    public Role getRole() { return role; }
    public String getInstitution() { return institution; }
    public boolean isDemo() { return Boolean.TRUE.equals(demo); }
    public Instant getCreatedAt() { return createdAt; }
}
