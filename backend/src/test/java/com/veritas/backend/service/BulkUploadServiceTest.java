package com.veritas.backend.service;

import com.veritas.backend.IntegrationTest;
import com.veritas.backend.model.Assignment;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.ResultActions;

import java.io.ByteArrayOutputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class BulkUploadServiceTest extends IntegrationTest {

    @LocalServerPort private int port;

    private static byte[] zip(Map<String, byte[]> files) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(out)) {
            for (var file : files.entrySet()) {
                zip.putNextEntry(new ZipEntry(file.getKey()));
                zip.write(file.getValue());
                zip.closeEntry();
            }
        }
        return out.toByteArray();
    }

    private static byte[] bytes(String text) {
        return text.getBytes(StandardCharsets.UTF_8);
    }

    private ResultActions upload(Assignment assignment, byte[] content) throws Exception {
        return mvc.perform(multipart("/api/classrooms/assignments/{id}/bulk", assignment.getId())
                .file(new MockMultipartFile("file", "work.zip", "application/zip", content)).header("Authorization", bearer("faculty")));
    }

    @Test
    void createsOneSubmissionForEachDocument() throws Exception {
        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("class/", new byte[0]);
        files.put("class/arjun_patel_essay.py", bytes("print('one')"));
        files.put("../../etc/mei-lin.txt", bytes("\uFEFFनमस्ते two"));
        files.put("__MACOSX/class/._arjun_patel_essay.py", bytes("junk"));
        files.put("class/.DS_Store", bytes("junk"));
        files.put("empty.txt", bytes("  "));
        files.put("photo.png", bytes("png"));
        files.put("binary.txt", new byte[]{1, 0, 2});
        files.put("report.pdf", bytes("%PDF"));
        files.put("old.doc", bytes("doc"));
        files.put("long.txt", bytes("a".repeat(ClassroomService.MAX_TEXT + 1)));

        Assignment assignment = newAssignment();
        upload(assignment, zip(files)).andExpect(status().isOk())
                .andExpect(jsonPath("$.created[*].filename", contains("arjun_patel_essay.py", "mei-lin.txt")))
                .andExpect(jsonPath("$.created[*].studentName", contains("Arjun Patel", "Mei Lin")))
                .andExpect(jsonPath("$.created[1].rawText", is("नमस्ते two")))
                .andExpect(jsonPath("$.created[*].studentEmail", everyItem(nullValue())))
                .andExpect(jsonPath("$.created[*].status", everyItem(is("PENDING"))))
                .andExpect(jsonPath("$.skipped[*].filename", contains("empty.txt", "photo.png", "binary.txt", "report.pdf", "old.doc", "long.txt")))
                .andExpect(jsonPath("$.skipped[4].reason", containsString(".docx")))
                .andExpect(jsonPath("$.skipped[5].reason", containsString("500000 characters")))
                .andExpect(jsonPath("$.skipped[3].reason", containsString("not reachable")));
        assertEquals(2, classroomService.countSubmissions(assignment.getId()));
    }

    @Test
    void limitsApplyToTheUncompressedSize() throws Exception {
        Assignment assignment = newAssignment();
        byte[] big = bytes("a".repeat(BulkUploadService.MAX_ENTRY_BYTES + 1));
        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("big_file.txt", big);
        files.put("ok_file.txt", bytes("fine"));
        upload(assignment, zip(files)).andExpect(status().isOk())
                .andExpect(jsonPath("$.created", hasSize(1)))
                .andExpect(jsonPath("$.skipped[0].reason", containsString("10 MB")));

        for (int i = 0; i < 5; i++) files.put("bomb" + i + ".txt", big);
        byte[] bomb = zip(files);
        assertTrue(bomb.length < 1024 * 1024, "The compressed file is small");
        upload(assignment, bomb).andExpect(status().isContentTooLarge()).andExpect(jsonPath("$.detail", containsString("50 MB")));

        files.clear();
        for (int i = 0; i <= BulkUploadService.MAX_ENTRIES; i++) files.put("f" + i + ".txt", bytes("x"));
        upload(assignment, zip(files)).andExpect(status().isContentTooLarge()).andExpect(jsonPath("$.detail", containsString("200")));
        assertEquals(1, classroomService.countSubmissions(assignment.getId()), "A rejected upload stores nothing");
    }

    @Test
    void rejectsAFileThatIsNotAZip() throws Exception {
        upload(newAssignment(), bytes("not a zip")).andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail", containsString("ZIP")));
        mvc.perform(multipart("/api/classrooms/assignments/1/bulk").header("Authorization", bearer("faculty"))).andExpect(status().isBadRequest());
    }

    /** MockMvc does not apply the multipart limits, so this test uses the real server. */
    @Test
    void oversizeUploadGives413() throws Exception {
        String head = "--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.zip\"\r\nContent-Type: application/zip\r\n\r\n";
        byte[] chunk = new byte[1024 * 1024];
        HttpRequest request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/api/classrooms/assignments/1/bulk"))
                .header("Authorization", bearer("faculty"))
                .header("Content-Type", "multipart/form-data; boundary=b")
                .POST(HttpRequest.BodyPublishers.concat(
                        HttpRequest.BodyPublishers.ofString(head),
                        HttpRequest.BodyPublishers.ofByteArrays(java.util.Collections.nCopies(52, chunk)),
                        HttpRequest.BodyPublishers.ofString("\r\n--b--\r\n")))
                .build();
        try (HttpClient client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).build()) {
            HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());
            assertEquals(413, response.statusCode(), response.body());
            assertTrue(response.body().contains("50 MB"), response.body());
        }
    }

    @Test
    void readsTheStudentNameFromTheFilename() {
        Map<String, String> expected = Map.of(
                "arjun_patel_essay.py", "Arjun Patel",
                "essay_arjun_patel.docx", "Arjun Patel",
                "Assignment3-rohan-gupta-final.txt", "Rohan Gupta",
                "Maria de Souza_12345_assignsubmission_file_work.pdf", "Maria De Souza",
                "o'brien.txt", "O'brien",
                "अर्जुन_पटेल.txt", "अर्जुन पटेल",
                "hw1.py", "Unknown student");
        expected.forEach((file, name) -> assertEquals(name, BulkUploadService.studentName(file), file));
    }

    @Test
    void usesOnlyTheBaseFilename() {
        assertEquals("x.py", BulkUploadService.baseName("..\\..\\windows/x.py"));
        assertEquals("x.py", BulkUploadService.baseName("a/b\\x\n.py"));
    }

    @Test
    void decodesCommonEncodings() {
        assertEquals("é", BulkUploadService.decode(new byte[]{(byte) 0xE9}));
        assertEquals("hi", BulkUploadService.decode("\uFEFFhi".getBytes(StandardCharsets.UTF_16LE)));
        assertNull(BulkUploadService.decode(new byte[]{'a', 0}));
    }
}
