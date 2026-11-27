package com.veritas.backend.auth;

import java.lang.annotation.*;

/**
 * Anyone can call the endpoint. A valid token still identifies the caller.
 * Each /api handler must have this annotation or {@link RequireRole}. A handler with neither answers 403.
 */
@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
public @interface PublicAccess {
    /** True when a wrong or expired token must give 401. The caller believes that the account counts. */
    boolean rejectInvalidToken() default false;
}
