using Core.Models;
using TimTruong.ApiService.Services;
using static TimTruong.ApiService.Services.RecommendationService;

namespace TimTruong.Tests.Unit;

public class RecommendationMatchTests
{
    private const int Uni = 1;

    private static Cutoff Thpt(int major, int year, decimal score, params SubjectCombination[] combos) =>
        new(major, Uni, "THPT", year, score, [.. combos]);

    private static HashSet<(int, string)> Current(params string[] codes) =>
        codes.Select(c => (Uni, c)).ToHashSet();

    [Fact]
    public void DroppedMethod_IsNotMatchedOnOldCutoffs()
    {
        // UIT case: THPT existed until 2025; the 2026 đề án only has TONGHOP.
        var cutoffs = new[] { Thpt(10, 2025, 24m, SubjectCombination.A00) };

        var matched = MatchMajors(cutoffs, Current("TONGHOP"), SubjectCombination.A00, 28m);

        Assert.Empty(matched);
    }

    [Fact]
    public void CurrentMethod_FallsBackToOlderCutoffOfSameCode()
    {
        // 2026 methods known from the đề án, 2026 cutoffs not published yet.
        var cutoffs = new[] { Thpt(10, 2025, 24m, SubjectCombination.A00) };

        var matched = MatchMajors(cutoffs, Current("THPT"), SubjectCombination.A00, 25m);

        Assert.Equal([10], matched);
    }

    [Fact]
    public void OnlyLatestYearIsCompared()
    {
        var cutoffs = new[]
        {
            Thpt(10, 2024, 20m, SubjectCombination.A00),
            Thpt(10, 2025, 26m, SubjectCombination.A00),
        };

        var matched = MatchMajors(cutoffs, Current("THPT"), SubjectCombination.A00, 23m);

        Assert.Empty(matched);
    }

    [Fact]
    public void EmptyCombos_MatchesAnyCombo()
    {
        // STU publishes one cutoff for every combo of a major.
        var cutoffs = new[] { Thpt(10, 2026, 15m) };

        var matched = MatchMajors(cutoffs, Current("THPT"), SubjectCombination.D01, 18m);

        Assert.Equal([10], matched);
    }

    [Fact]
    public void OtherCombo_IsNotMatched()
    {
        var cutoffs = new[] { Thpt(10, 2026, 15m, SubjectCombination.A00, SubjectCombination.A01) };

        var matched = MatchMajors(cutoffs, Current("THPT"), SubjectCombination.D01, 29m);

        Assert.Empty(matched);
    }
}
