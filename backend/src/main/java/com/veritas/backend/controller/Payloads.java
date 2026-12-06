package com.veritas.backend.controller;

import java.util.Map;

/** Reads values from an untyped JSON body. A wrong type gives an IllegalArgumentException, which answers 400. */
final class Payloads {

    private Payloads() {}

    static String text(Map<String, Object> payload, String key) {
        return text(payload, key, null);
    }

    static String text(Map<String, Object> payload, String key, String whenBlank) {
        Object value = payload.get(key);
        if (value == null || (value instanceof String s && s.isBlank())) return whenBlank;
        if (value instanceof String || value instanceof Number || value instanceof Boolean) return value.toString();
        throw new IllegalArgumentException(key + " must be text.");
    }

    static String requiredText(Map<String, Object> payload, String key) {
        String value = text(payload, key);
        if (value == null) throw new IllegalArgumentException(key + " is required.");
        return value;
    }

    /** Null when the key has no value. */
    static Double number(Map<String, Object> payload, String key) {
        String value = text(payload, key);
        if (value == null) return null;
        try {
            return Double.valueOf(value);
        } catch (NumberFormatException ex) {
            throw new IllegalArgumentException(key + " must be a number.");
        }
    }

    static boolean flag(Map<String, Object> payload, String key, boolean whenBlank) {
        String value = text(payload, key);
        return value == null ? whenBlank : Boolean.parseBoolean(value);
    }
}
