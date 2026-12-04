package com.veritas.backend.service;

import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Simple writing-style measures, computed from the text.
 * They describe the text. They do not identify an author.
 *
 * @param typeTokenRatio different words divided by all words
 * @param yulesK         Yule's K: 10^4 * (sum(i^2 * V_i) - N) / N^2
 * @param burstiness     standard deviation of sentence length divided by its mean
 */
public record TextStylometry(int words, int sentences, double typeTokenRatio, double yulesK, double burstiness) {

    private static final Pattern WORD = Pattern.compile("[\\p{L}\\p{N}_]+");
    private static final Pattern SENTENCE_END = Pattern.compile("[.!?\\u0964]+(?=\\s|$)|\\R+");

    public static TextStylometry of(String text) {
        String source = text == null ? "" : text;
        Map<String, Integer> frequencies = new HashMap<>();
        long total = 0;
        Matcher matcher = WORD.matcher(source);
        while (matcher.find()) {
            frequencies.merge(matcher.group().toLowerCase(Locale.ROOT), 1, Integer::sum);
            total++;
        }
        if (total == 0) return new TextStylometry(0, 0, 0, 0, 0);

        long squares = 0;
        for (int count : frequencies.values()) squares += (long) count * count;
        double yulesK = 10_000.0 * (squares - total) / ((double) total * total);

        List<Integer> lengths = new ArrayList<>();
        for (String sentence : SENTENCE_END.split(source)) {
            int length = 0;
            Matcher words = WORD.matcher(sentence);
            while (words.find()) length++;
            if (length > 0) lengths.add(length);
        }
        double mean = (double) total / lengths.size();
        double variance = 0;
        for (int length : lengths) variance += (length - mean) * (length - mean);
        double burstiness = Math.sqrt(variance / lengths.size()) / mean;

        return new TextStylometry((int) total, lengths.size(), (double) frequencies.size() / total, yulesK, burstiness);
    }

    /** Fixed four-decimal form. The ledger hashes this text. */
    String canonical() {
        return String.format(Locale.ROOT, "words=%d,sentences=%d,ttr=%.4f,yules_k=%.4f,burstiness=%.4f",
                words, sentences, typeTokenRatio, yulesK, burstiness);
    }
}
