package com.veritas.backend.repository;

import com.veritas.backend.model.UserSession;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.Optional;

public interface UserSessionRepository extends JpaRepository<UserSession, Long> {
    Optional<UserSession> findByTokenHash(String tokenHash);

    @Modifying
    @Transactional
    @Query("delete from UserSession s where s.tokenHash = :tokenHash")
    int deleteToken(String tokenHash);

    @Modifying
    @Transactional
    @Query("delete from UserSession s where s.expiresAt < :now")
    int deleteExpired(Instant now);
}
