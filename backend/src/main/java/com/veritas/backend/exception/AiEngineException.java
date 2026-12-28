package com.veritas.backend.exception;

import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.web.server.ResponseStatusException;

/** The AI engine did not give a usable answer. The two subclasses need different handling. */
public abstract sealed class AiEngineException extends ResponseStatusException {

    private AiEngineException(HttpStatusCode status, String detail, Throwable cause) {
        super(status, detail, cause);
    }

    /** The engine is down, too slow, or answered with a server error. A fallback can help. */
    public static final class Unavailable extends AiEngineException {
        public Unavailable(String detail, Throwable cause) {
            super(HttpStatus.SERVICE_UNAVAILABLE, detail, cause);
        }
    }

    /** The engine is up and rejected the request. A fallback would hide the real problem. */
    public static final class Rejected extends AiEngineException {
        private final String engineDetail;

        public Rejected(HttpStatusCode status, int engineStatus, String engineDetail, Throwable cause) {
            super(status, "The AI engine rejected the request (" + engineStatus + "): " + engineDetail, cause);
            this.engineDetail = engineDetail;
        }

        /** Only the message of the engine, for example "The file is password-protected." */
        public String getEngineDetail() { return engineDetail; }
    }
}
