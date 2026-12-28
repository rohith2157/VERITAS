package com.veritas.backend.service;

import com.veritas.backend.model.Submission;
import org.springframework.stereotype.Service;

import java.util.List;

/** Writes submissions as RFC 4180 CSV. */
@Service
public class CsvExportService {

    private static final String HEADER = "Submission ID,Student name,Student email,Filename,Submitted at,Status,"
            + "Similarity %,Top match,Top match %,Final marks,Marks deducted,Rubric note,Review decision,Demo,Erased,Ledger hash";

    public String export(List<Submission> submissions) {
        StringBuilder out = new StringBuilder(HEADER).append("\r\n");
        for (Submission s : submissions) {
            Object[] cells = {s.getId(), s.getStudentName(), s.getStudentEmail(), s.getFilename(), s.getSubmittedAt(),
                    s.getStatus(), s.getSimilarityScore(), s.getTopMatchName(), s.getTopMatchScore(), s.getFinalMarks(),
                    s.getRubricDeductions(), s.getPenaltyReason(), s.getReviewDecision(), s.isDemo(), s.isErased(), s.getLedgerHash()};
            for (int i = 0; i < cells.length; i++) {
                if (i > 0) out.append(',');
                out.append(cell(cells[i]));
            }
            out.append("\r\n");
        }
        return out.toString();
    }

    /** A spreadsheet runs a cell that starts with one of these characters as a formula. A quote prevents it. */
    static String cell(Object value) {
        if (value == null) return "";
        String text = value.toString();
        if (!(value instanceof Number) && !text.isEmpty() && "=+-@\t\r".indexOf(text.charAt(0)) >= 0) text = "'" + text;
        boolean quote = text.contains(",") || text.contains("\"") || text.contains("\n") || text.contains("\r");
        return quote ? "\"" + text.replace("\"", "\"\"") + "\"" : text;
    }
}
