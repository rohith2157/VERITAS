package com.veritas.backend.service;

import com.veritas.backend.exception.AiEngineException;
import com.veritas.backend.model.Submission;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.*;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.zip.ZipEntry;
import java.util.zip.ZipException;
import java.util.zip.ZipFile;

/** Creates one submission for each document in a ZIP file. */
@Service
public class BulkUploadService {

    static final int MAX_ENTRIES = 200;
    static final int MAX_ENTRY_BYTES = 10 * 1024 * 1024;
    static final long MAX_TOTAL_BYTES = 50L * 1024 * 1024;

    private static final Logger log = LoggerFactory.getLogger(BulkUploadService.class);

    private static final Set<String> TEXT_TYPES = Set.of("txt", "md", "markdown", "tex", "csv", "json", "xml", "yaml", "yml",
            "html", "css", "js", "jsx", "ts", "tsx", "py", "java", "c", "h", "cc", "cpp", "hpp", "cs", "go", "rs", "rb",
            "php", "kt", "swift", "scala", "sql", "sh", "r", "m");
    private static final Set<String> ENGINE_TYPES = Set.of("pdf", "docx");
    private static final Set<String> OLD_TYPES = Set.of("doc", "rtf");

    /** Words in a filename that describe the work, not the student. */
    private static final Set<String> WORK_WORDS = Set.of("essay", "assignment", "assign", "assignsubmission", "homework", "hw",
            "final", "draft", "submission", "submit", "report", "project", "lab", "paper", "copy", "version", "file", "code",
            "answer", "answers", "solution", "exercise", "task", "document", "doc", "main", "new", "impl", "test", "onlinetext");

    public record Skipped(String filename, String reason) {}

    public record BulkResult(List<Submission> created, List<Skipped> skipped) {}

    private record Document(String filename, String text) {}

    private final ClassroomService classroomService;
    private final AiEngineClient aiEngineClient;
    private final TransactionTemplate transaction;

    public BulkUploadService(ClassroomService classroomService, AiEngineClient aiEngineClient, TransactionTemplate transaction) {
        this.classroomService = classroomService;
        this.aiEngineClient = aiEngineClient;
        this.transaction = transaction;
    }

    public BulkResult upload(Long assignmentId, MultipartFile file, boolean demo) {
        classroomService.getAssignment(assignmentId);
        if (file.isEmpty()) throw new IllegalArgumentException("The ZIP file is empty.");

        List<Document> documents = new ArrayList<>();
        List<Skipped> skipped = new ArrayList<>();
        Path temp = null;
        try {
            temp = Files.createTempFile("veritas-bulk-", ".zip");
            try (InputStream in = file.getInputStream()) {
                Files.copy(in, temp, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            }
            try (ZipFile zip = open(temp)) {
                read(zip, documents, skipped);
            }
        } catch (ZipException notZip) {
            throw new IllegalArgumentException("The file is not a readable ZIP file.");
        } catch (IOException ex) {
            throw new java.io.UncheckedIOException("The server could not read the upload.", ex);
        } finally {
            if (temp != null) deleteQuietly(temp);
        }

        List<Submission> created = transaction.execute(status -> documents.stream()
                .map(d -> classroomService.createSubmission(assignmentId, studentName(d.filename()), null, d.filename(), d.text(), demo, null))
                .toList());
        log.info("Bulk upload to assignment {}: {} created, {} skipped", assignmentId, created.size(), skipped.size());
        return new BulkResult(created, skipped);
    }

    private static ZipFile open(Path path) throws IOException {
        try {
            return new ZipFile(path.toFile(), StandardCharsets.UTF_8);
        } catch (ZipException badNames) {
            return new ZipFile(path.toFile(), Charset.forName("IBM437")); // Old Windows tools use this for names.
        }
    }

    private void read(ZipFile zip, List<Document> documents, List<Skipped> skipped) {
        long total = 0;
        int count = 0;
        String engineDown = null;
        for (Enumeration<? extends ZipEntry> entries = zip.entries(); entries.hasMoreElements(); ) {
            ZipEntry entry = entries.nextElement();
            if (entry.isDirectory() || isHidden(entry.getName())) continue;
            if (++count > MAX_ENTRIES) throw tooLarge("The ZIP file has more than " + MAX_ENTRIES + " files.");

            String filename = baseName(entry.getName());
            String extension = extension(filename);
            boolean viaEngine = ENGINE_TYPES.contains(extension);
            if (!viaEngine && !TEXT_TYPES.contains(extension)) {
                skipped.add(new Skipped(filename, OLD_TYPES.contains(extension)
                        ? "Old Word and RTF files are not supported. Save the file as .docx or .pdf."
                        : "This file type is not supported."));
                continue;
            }
            try {
                byte[] content = readLimited(zip, entry, MAX_TOTAL_BYTES - total);
                total += content.length;
                if (content.length > MAX_ENTRY_BYTES) {
                    skipped.add(new Skipped(filename, "The file is larger than 10 MB."));
                    continue;
                }
                if (viaEngine && engineDown != null) {
                    skipped.add(new Skipped(filename, engineDown));
                    continue;
                }
                String text;
                if (viaEngine) {
                    AiEngineClient.Extraction extraction = aiEngineClient.extractText(filename, content);
                    if (extraction.ocrRequired()) {
                        skipped.add(new Skipped(filename, "The file is a scan. It has pictures of pages but no text."));
                        continue;
                    }
                    text = extraction.text();
                } else {
                    text = decode(content);
                }
                if (text == null) {
                    skipped.add(new Skipped(filename, "The file is not a text file."));
                } else if (text.isBlank()) {
                    skipped.add(new Skipped(filename, "The file has no text."));
                } else if (text.length() > ClassroomService.MAX_TEXT) {
                    skipped.add(new Skipped(filename, "The text has more than " + ClassroomService.MAX_TEXT + " characters."));
                } else {
                    documents.add(new Document(filename, text));
                }
            } catch (AiEngineException.Unavailable down) {
                engineDown = "The server cannot read PDF and Word files now. " + down.getReason();
                skipped.add(new Skipped(filename, engineDown));
            } catch (AiEngineException.Rejected rejected) {
                skipped.add(new Skipped(filename, rejected.getEngineDetail()));
            } catch (IOException damaged) {
                skipped.add(new Skipped(filename, "The file is damaged or has a password."));
            }
        }
    }

    /**
     * Counts bytes while it reads, because a ZIP header can state a false size.
     * Returns one byte more than the entry limit when the entry is too large.
     */
    private static byte[] readLimited(ZipFile zip, ZipEntry entry, long totalLeft) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        try (InputStream in = zip.getInputStream(entry)) {
            int n;
            while (out.size() <= MAX_ENTRY_BYTES
                    && (n = in.read(buffer, 0, Math.min(buffer.length, MAX_ENTRY_BYTES + 1 - out.size()))) > 0) {
                out.write(buffer, 0, n);
                if (out.size() > totalLeft) throw tooLarge("The ZIP file holds more than 50 MB of files.");
            }
        }
        return out.toByteArray();
    }

    /** Returns null for binary content. */
    static String decode(byte[] content) {
        if (startsWith(content, 0xFF, 0xFE) || startsWith(content, 0xFE, 0xFF)) {
            return new String(content, StandardCharsets.UTF_16);
        }
        for (byte b : content) if (b == 0) return null;
        int offset = startsWith(content, 0xEF, 0xBB, 0xBF) ? 3 : 0;
        try {
            return StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(content, offset, content.length - offset)).toString();
        } catch (CharacterCodingException notUtf8) {
            return new String(content, Charset.forName("windows-1252"));
        }
    }

    private static boolean startsWith(byte[] content, int... prefix) {
        if (content.length < prefix.length) return false;
        for (int i = 0; i < prefix.length; i++) if ((content[i] & 0xFF) != prefix[i]) return false;
        return true;
    }

    private static boolean isHidden(String path) {
        for (String part : path.split("[/\\\\]")) {
            if (part.equals("__MACOSX") || (part.startsWith(".") && !part.equals(".") && !part.equals(".."))) return true;
        }
        return false;
    }

    /** Only the last part of the path. The server never writes this name to disk. */
    static String baseName(String path) {
        String name = path.substring(Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\')) + 1).replaceAll("\\p{Cntrl}", "");
        return name.length() > 200 ? name.substring(name.length() - 200) : name;
    }

    private static String extension(String filename) {
        int dot = filename.lastIndexOf('.');
        return dot < 0 ? "" : filename.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    /**
     * A best effort. "arjun_patel_essay.py" gives "Arjun Patel". A teacher must check the name.
     * Moodle exports start with "Full Name_12345_", so a first part with a space is the name.
     */
    static String studentName(String filename) {
        int dot = filename.lastIndexOf('.');
        String stem = dot > 0 ? filename.substring(0, dot) : filename;
        int underscore = stem.indexOf('_');
        if (underscore > 0 && stem.substring(0, underscore).trim().contains(" ")) stem = stem.substring(0, underscore);

        List<String> words = new ArrayList<>();
        for (String word : stem.split("[_\\-\\s.,()]+")) {
            if (word.isEmpty()) continue;
            boolean partOfName = word.codePoints().allMatch(c -> Character.isLetter(c) || Character.getType(c) == Character.NON_SPACING_MARK
                    || Character.getType(c) == Character.COMBINING_SPACING_MARK || c == '\'')
                    && !WORK_WORDS.contains(word.toLowerCase(Locale.ROOT));
            if (partOfName) {
                words.add(word.substring(0, 1).toUpperCase(Locale.ROOT) + word.substring(1));
            } else if (!words.isEmpty()) {
                break;
            }
            if (words.size() == 3) break;
        }
        return words.isEmpty() ? "Unknown student" : String.join(" ", words);
    }

    private static ResponseStatusException tooLarge(String detail) {
        return new ResponseStatusException(HttpStatus.CONTENT_TOO_LARGE, detail);
    }

    private static void deleteQuietly(Path path) {
        try {
            Files.deleteIfExists(path);
        } catch (IOException ex) {
            log.warn("Could not remove the temporary file {}", path);
        }
    }
}
