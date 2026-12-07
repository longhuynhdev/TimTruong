using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace TimTruong.ApiService.Migrations
{
    /// <summary>
    /// Replaces AdmissionRequirements.ExamType/Year/SubjectCombination with a per school-year
    /// AdmissionMethod and a combo array. Existing rows move to standard THPT / DGNL methods,
    /// whose name/description must match STANDARD_METHODS in etl/etl_methods.py so a later
    /// ETL run is a no-op for them.
    /// </summary>
    public partial class AdmissionMethods : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "AdmissionMethods",
                columns: table => new
                {
                    Id = table.Column<int>(type: "integer", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    UniversityId = table.Column<int>(type: "integer", nullable: false),
                    Year = table.Column<int>(type: "integer", nullable: false),
                    Code = table.Column<string>(type: "character varying(50)", maxLength: 50, nullable: false),
                    Name = table.Column<string>(type: "character varying(200)", maxLength: 200, nullable: false),
                    Category = table.Column<int>(type: "integer", nullable: false),
                    MaxScore = table.Column<decimal>(type: "numeric", nullable: false),
                    Description = table.Column<string>(type: "text", nullable: false),
                    FormulaExpr = table.Column<string>(type: "text", nullable: true),
                    FormulaStatus = table.Column<int>(type: "integer", nullable: false),
                    FormulaExamples = table.Column<string>(type: "jsonb", nullable: true),
                    SourceUrl = table.Column<string>(type: "character varying(500)", maxLength: 500, nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_AdmissionMethods", x => x.Id);
                    table.ForeignKey(
                        name: "FK_AdmissionMethods_Universities_UniversityId",
                        column: x => x.UniversityId,
                        principalTable: "Universities",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "ConversionTables",
                columns: table => new
                {
                    Id = table.Column<int>(type: "integer", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    Key = table.Column<string>(type: "character varying(100)", maxLength: 100, nullable: false),
                    Year = table.Column<int>(type: "integer", nullable: false),
                    Points = table.Column<string>(type: "jsonb", nullable: false),
                    SourceUrl = table.Column<string>(type: "character varying(500)", maxLength: 500, nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ConversionTables", x => x.Id);
                });

            migrationBuilder.CreateIndex(
                name: "IX_AdmissionMethods_UniversityId_Year_Code",
                table: "AdmissionMethods",
                columns: new[] { "UniversityId", "Year", "Code" },
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_ConversionTables_Key_Year",
                table: "ConversionTables",
                columns: new[] { "Key", "Year" },
                unique: true);

            migrationBuilder.AddColumn<int>(
                name: "AdmissionMethodId",
                table: "AdmissionRequirements",
                type: "integer",
                nullable: true);

            migrationBuilder.AddColumn<int[]>(
                name: "SubjectCombinations",
                table: "AdmissionRequirements",
                type: "integer[]",
                nullable: false,
                defaultValue: new int[0]);

            // Old ExamType: 0 = THPTQG, 1 = ĐGNL. New Category: 0 = Thpt, 1 = DgnlHcm. FormulaStatus 2 = Verified.
            migrationBuilder.Sql("""
                INSERT INTO "AdmissionMethods"
                    ("UniversityId", "Year", "Code", "Name", "Category", "MaxScore", "Description", "FormulaExpr", "FormulaStatus")
                SELECT DISTINCT m."UniversityId", ar."Year",
                    CASE ar."ExamType" WHEN 0 THEN 'THPT' ELSE 'DGNL' END,
                    CASE ar."ExamType" WHEN 0 THEN 'Xét điểm thi tốt nghiệp THPT'
                                       ELSE 'Xét điểm thi đánh giá năng lực ĐHQG-HCM' END,
                    ar."ExamType",
                    CASE ar."ExamType" WHEN 0 THEN 30 ELSE 1200 END,
                    CASE ar."ExamType" WHEN 0 THEN 'Tổng điểm 3 môn của tổ hợp xét tuyển trong kỳ thi tốt nghiệp THPT, thang 30.'
                                       ELSE 'Điểm bài thi đánh giá năng lực do ĐHQG-HCM tổ chức, thang 1200.' END,
                    CASE ar."ExamType" WHEN 0 THEN 'thpt' ELSE 'dgnl' END,
                    2
                FROM "AdmissionRequirements" ar
                JOIN "Majors" m ON m."Id" = ar."MajorId";
                """);

            migrationBuilder.Sql("""
                UPDATE "AdmissionRequirements" ar
                   SET "AdmissionMethodId" = am."Id",
                       "SubjectCombinations" = CASE WHEN ar."SubjectCombination" IS NULL THEN '{}'::integer[]
                                                    ELSE ARRAY[ar."SubjectCombination"] END
                  FROM "Majors" m, "AdmissionMethods" am
                 WHERE m."Id" = ar."MajorId"
                   AND am."UniversityId" = m."UniversityId"
                   AND am."Year" = ar."Year"
                   AND am."Code" = CASE ar."ExamType" WHEN 0 THEN 'THPT' ELSE 'DGNL' END;
                """);

            migrationBuilder.DropIndex(
                name: "IX_AdmissionRequirements_MajorId",
                table: "AdmissionRequirements");

            migrationBuilder.DropColumn(name: "ExamType", table: "AdmissionRequirements");
            migrationBuilder.DropColumn(name: "SubjectCombination", table: "AdmissionRequirements");
            migrationBuilder.DropColumn(name: "Year", table: "AdmissionRequirements");

            migrationBuilder.AlterColumn<int>(
                name: "AdmissionMethodId",
                table: "AdmissionRequirements",
                type: "integer",
                nullable: false,
                oldClrType: typeof(int),
                oldType: "integer",
                oldNullable: true);

            migrationBuilder.CreateIndex(
                name: "IX_AdmissionRequirements_AdmissionMethodId",
                table: "AdmissionRequirements",
                column: "AdmissionMethodId");

            migrationBuilder.CreateIndex(
                name: "IX_AdmissionRequirements_MajorId_AdmissionMethodId_SubjectComb~",
                table: "AdmissionRequirements",
                columns: new[] { "MajorId", "AdmissionMethodId", "SubjectCombinations" },
                unique: true);

            migrationBuilder.AddForeignKey(
                name: "FK_AdmissionRequirements_AdmissionMethods_AdmissionMethodId",
                table: "AdmissionRequirements",
                column: "AdmissionMethodId",
                principalTable: "AdmissionMethods",
                principalColumn: "Id",
                onDelete: ReferentialAction.Restrict);
        }

        /// <inheritdoc />
        /// <remarks>
        /// Lossy: cutoffs of non-standard methods (composite, học bạ, …) cannot be expressed
        /// with ExamType and are deleted; a multi-combo row keeps only its first combo.
        /// </remarks>
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropForeignKey(
                name: "FK_AdmissionRequirements_AdmissionMethods_AdmissionMethodId",
                table: "AdmissionRequirements");

            migrationBuilder.DropIndex(
                name: "IX_AdmissionRequirements_AdmissionMethodId",
                table: "AdmissionRequirements");

            migrationBuilder.DropIndex(
                name: "IX_AdmissionRequirements_MajorId_AdmissionMethodId_SubjectComb~",
                table: "AdmissionRequirements");

            migrationBuilder.Sql("""
                DELETE FROM "AdmissionRequirements" ar
                 USING "AdmissionMethods" am
                 WHERE am."Id" = ar."AdmissionMethodId"
                   AND (am."FormulaExpr" IS NULL OR am."FormulaExpr" NOT IN ('thpt', 'dgnl'));
                """);

            migrationBuilder.AddColumn<int>(name: "ExamType", table: "AdmissionRequirements", type: "integer", nullable: false, defaultValue: 0);
            migrationBuilder.AddColumn<int>(name: "SubjectCombination", table: "AdmissionRequirements", type: "integer", nullable: true);
            migrationBuilder.AddColumn<int>(name: "Year", table: "AdmissionRequirements", type: "integer", nullable: false, defaultValue: 0);

            migrationBuilder.Sql("""
                UPDATE "AdmissionRequirements" ar
                   SET "ExamType" = CASE am."FormulaExpr" WHEN 'thpt' THEN 0 ELSE 1 END,
                       "Year" = am."Year",
                       "SubjectCombination" = ar."SubjectCombinations"[1]
                  FROM "AdmissionMethods" am
                 WHERE am."Id" = ar."AdmissionMethodId";
                """);

            migrationBuilder.DropColumn(name: "SubjectCombinations", table: "AdmissionRequirements");
            migrationBuilder.DropColumn(name: "AdmissionMethodId", table: "AdmissionRequirements");

            migrationBuilder.DropTable(name: "AdmissionMethods");
            migrationBuilder.DropTable(name: "ConversionTables");

            migrationBuilder.CreateIndex(
                name: "IX_AdmissionRequirements_MajorId",
                table: "AdmissionRequirements",
                column: "MajorId");
        }
    }
}
