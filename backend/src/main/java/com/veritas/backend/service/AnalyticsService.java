package com.veritas.backend.service;

import com.veritas.backend.auth.AccessService;
import com.veritas.backend.model.Assignment;
import com.veritas.backend.model.ReviewDecision;
import com.veritas.backend.model.User;
import com.veritas.backend.repository.*;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.util.*;
import java.util.stream.Collectors;

/** Counts and means over stored submissions. Erased submissions do not count. */
@Service
public class AnalyticsService {

    private static final int RECENT_DAYS = 14;
    private static final int TOP_PAIRS = 5;

    public record Totals(long classrooms, long assignments, long submissions, long evaluated, long pending, long flagged, long awaitingReview) {}
    public record UgcCount(int level, String label, long count) {}
    public record Bin(int from, int to, long count) {}
    public record AssignmentStats(Long assignmentId, String title, long submissions, long flagged, Double meanSimilarity) {}
    public record DayCount(LocalDate date, long count) {}
    public record Pair(Long submissionId, String studentName, String matchName, Double score) {}
    public record Overview(Totals totals, Double meanSimilarity, List<UgcCount> ugcDistribution, List<Bin> histogram,
                           Map<ReviewDecision, Long> reviewDecisions, List<AssignmentStats> byAssignment,
                           List<DayCount> recent, List<Pair> topPairs) {}

    private final ClassroomRepository classrooms;
    private final AssignmentRepository assignments;
    private final SubmissionRepository submissions;

    public AnalyticsService(ClassroomRepository classrooms, AssignmentRepository assignments, SubmissionRepository submissions) {
        this.classrooms = classrooms;
        this.assignments = assignments;
        this.submissions = submissions;
    }

    /** The counts are public. Only staff see names, and demo staff see names of demo rows only. */
    public Overview overview(User caller) {
        List<SubmissionSummary> all = submissions.findSummaries();
        List<SubmissionSummary> evaluated = all.stream().filter(SubmissionSummary::evaluated).toList();
        List<Assignment> assignmentList = assignments.findAll();

        Totals totals = new Totals(classrooms.count(), assignmentList.size(), all.size(), evaluated.size(),
                all.size() - evaluated.size(),
                all.stream().filter(SubmissionSummary::flagged).count(),
                all.stream().filter(AnalyticsService::awaitsReview).count());

        List<Pair> pairs = AccessService.isStaff(caller)
                ? topPairs(evaluated.stream().filter(s -> AccessService.canRead(caller, s)).toList()) : List.of();
        return new Overview(totals, mean(evaluated), ugc(evaluated), histogram(evaluated), decisions(all),
                byAssignment(assignmentList, all), recent(all, LocalDate.now()), pairs);
    }

    private static boolean awaitsReview(SubmissionSummary s) {
        return s.flagged() && (s.reviewDecision() == null || s.reviewDecision() == ReviewDecision.NEEDS_INFO);
    }

    private static Double mean(List<SubmissionSummary> evaluated) {
        OptionalDouble mean = evaluated.stream().mapToDouble(SubmissionSummary::similarityScore).average();
        return mean.isPresent() ? Math.round(mean.getAsDouble() * 100.0) / 100.0 : null;
    }

    private static List<UgcCount> ugc(List<SubmissionSummary> evaluated) {
        long[] counts = new long[4];
        for (SubmissionSummary s : evaluated) counts[Ugc2018.level(s.similarityScore())]++;
        List<UgcCount> result = new ArrayList<>();
        for (int level = 0; level < 4; level++) result.add(new UgcCount(level, Ugc2018.THRESHOLDS.get(level), counts[level]));
        return result;
    }

    /** Ten bins. A bin includes its lower edge. The last bin also includes 100. */
    private static List<Bin> histogram(List<SubmissionSummary> evaluated) {
        long[] counts = new long[10];
        for (SubmissionSummary s : evaluated) counts[Math.clamp((int) (s.similarityScore() / 10), 0, 9)]++;
        List<Bin> bins = new ArrayList<>();
        for (int i = 0; i < 10; i++) bins.add(new Bin(i * 10, (i + 1) * 10, counts[i]));
        return bins;
    }

    private static Map<ReviewDecision, Long> decisions(List<SubmissionSummary> all) {
        Map<ReviewDecision, Long> counts = new EnumMap<>(ReviewDecision.class);
        for (ReviewDecision decision : ReviewDecision.values()) counts.put(decision, 0L);
        for (SubmissionSummary s : all) if (s.reviewDecision() != null) counts.merge(s.reviewDecision(), 1L, Long::sum);
        return counts;
    }

    private static List<AssignmentStats> byAssignment(List<Assignment> assignments, List<SubmissionSummary> all) {
        Map<Long, List<SubmissionSummary>> groups = all.stream().collect(Collectors.groupingBy(SubmissionSummary::assignmentId));
        return assignments.stream().map(a -> {
            List<SubmissionSummary> own = groups.getOrDefault(a.getId(), List.of());
            return new AssignmentStats(a.getId(), a.getTitle(), own.size(), own.stream().filter(SubmissionSummary::flagged).count(),
                    mean(own.stream().filter(SubmissionSummary::evaluated).toList()));
        }).toList();
    }

    /** The last 14 days, oldest first. A day without submissions has the count 0. */
    private static List<DayCount> recent(List<SubmissionSummary> all, LocalDate today) {
        Map<LocalDate, Long> perDay = all.stream().filter(s -> s.submittedAt() != null)
                .collect(Collectors.groupingBy(s -> s.submittedAt().toLocalDate(), Collectors.counting()));
        List<DayCount> days = new ArrayList<>();
        for (int back = RECENT_DAYS - 1; back >= 0; back--) {
            LocalDate day = today.minusDays(back);
            days.add(new DayCount(day, perDay.getOrDefault(day, 0L)));
        }
        return days;
    }

    /** Two submissions that match each other make one pair, with the higher score. */
    private static List<Pair> topPairs(List<SubmissionSummary> evaluated) {
        Set<Long> ids = evaluated.stream().map(SubmissionSummary::id).collect(Collectors.toSet());
        Set<List<Long>> seen = new HashSet<>();
        return evaluated.stream()
                .filter(s -> s.topMatchScore() != null && ids.contains(s.topMatchId()))
                .sorted(Comparator.comparing(SubmissionSummary::topMatchScore).reversed())
                .filter(s -> seen.add(List.of(Math.min(s.id(), s.topMatchId()), Math.max(s.id(), s.topMatchId()))))
                .limit(TOP_PAIRS)
                .map(s -> new Pair(s.id(), s.studentName(), s.topMatchName(), s.topMatchScore()))
                .toList();
    }
}
