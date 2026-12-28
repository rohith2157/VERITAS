package com.veritas.backend.auth;

import com.veritas.backend.model.Role;

import java.lang.annotation.*;

/** The endpoint needs a bearer token with one of these roles. No roles means that any account is enough. */
@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
public @interface RequireRole {
    Role[] value() default {};
}
