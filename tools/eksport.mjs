import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const [reportPath, metricsPath, filename, previewDir] = process.argv.slice(2);
const report = JSON.parse(await fs.readFile(reportPath, "utf8"));
const metrics = JSON.parse(await fs.readFile(metricsPath, "utf8"));
const workbook = Workbook.create();
const localePercent = new Intl.NumberFormat("pl-PL", { style: "percent", maximumFractionDigits: 1 });
const totalPages = report.coverage.length;
const completed = report.coverage.filter((row) => row[2] > 0).length;
const alternate = report.coverage.filter((row) => row[5] !== null).length;
const low = report.coverage.filter((row) => row[1] === "Sprawdź odczyt").length;

function addTable({ name, tableName, title, note, headers, rows, widths, height }) {
  const sheet = workbook.worksheets.add(name);
  const endColumn = String.fromCharCode(64 + headers.length);
  const lastRow = 5 + rows.length;
  sheet.showGridLines = false;
  sheet.mergeCells(`A2:${endColumn}2`);
  sheet.mergeCells(`A3:${endColumn}3`);
  sheet.getRange("A2").values = [[title]];
  sheet.getRange("A3").values = [[note]];
  sheet.getRange("A2").format = { rowHeight: 25, font: { name: "Calibri", size: 15, bold: true, color: "#18334B" } };
  sheet.getRange("A3").format = { rowHeight: 25, font: { name: "Calibri", size: 11, color: "#405569" } };
  const data = sheet.getRange(`A5:${endColumn}${lastRow}`);
  data.values = [headers, ...rows];
  if (rows.length) {
    const body = sheet.getRange(`A6:${endColumn}${lastRow}`);
    body.format = { font: { name: "Calibri", size: 11 }, verticalAlignment: "center",
      wrapText: true, rowHeight: height };
  }
  const table = sheet.tables.add(`A5:${endColumn}${lastRow}`, true, tableName);
  table.style = "TableStyleMedium2";
  sheet.getRange(`A5:${endColumn}5`).format = {
    fill: "#18334B", font: { name: "Calibri", color: "#FFFFFF", bold: true },
    rowHeight: 34, wrapText: true, verticalAlignment: "center",
  };
  for (const [index, width] of widths.entries()) {
    const column = String.fromCharCode(65 + index);
    sheet.getRange(`${column}:${column}`).format.columnWidthPx = width;
  }
  sheet.freezePanes.freezeRows(5);
  return sheet;
}

const evidence = addTable({
  name: "Sprawdzone cytaty", tableName: "SprawdzoneCytaty",
  title: "Lektury Władysława Stanisława Reymonta",
  note: `Źródło: ${report.source}. Status określa zakres lektury albo rodzaj wzmianki.`,
  headers: ["Tytuł", "Autor", "Status", "Cytat ze skanu", "List / okoliczność",
    "Strona drukowana", "Strona PDF", "Odsyłacz", "Uwagi"],
  rows: report.evidence.map((row) => [...row.slice(0, 7), "Otwórz PDF", row[8]]),
  widths: [210, 160, 195, 460, 230, 93, 70, 105, 320],
  height: 77,
});
if (report.evidence.length) {
  for (const [index, row] of report.evidence.entries()) {
    const line = index + 6;
    evidence.getRange(`H${line}`).format.font.color = "#135F91";
    const estimatedLines = Math.ceil(row[3].length / 63);
    if (estimatedLines > 4) {
      evidence.getRange(`A${line}:I${line}`).format.rowHeight = 19 * estimatedLines + 8;
    }
  }
}

const candidates = addTable({
  name: "Do sprawdzenia", tableName: "TropyAutomatyczne",
  title: "Świadectwa do sprawdzenia",
  note: `Źródło: ${report.source}. OCR może zawierać błędy. Strona PDF pozwala przejść do skanu.`,
  headers: ["Strona PDF", "Autor tekstu", "Tytuł", "Zakres", "Cytat", "Uzasadnienie"],
  rows: report.candidates.filter((row) => row[11]).map((row) => [row[0], row[11], row[9], row[1], row[4], row[8]]),
  widths: [76, 165, 185, 165, 440, 290],
  height: 75,
});

const coverage = addTable({
  name: "Pokrycie PDF", tableName: "PokryciePDF",
  title: `Tekst OCR zapisany dla ${completed} z ${totalPages} stron PDF`,
  note: `Drugi OCR na ${alternate} stronach. ${low} stron z oceną pierwszego OCR poniżej 80. `
    + `Próbka ${metrics.sample.length} fragmentów (bez cyfr i interpunkcji): ${localePercent.format(metrics.best_accuracy)} zgodności.`,
  headers: ["Strona PDF", "Status pierwszego OCR", "Znaki OCR", "Znaki z warstwy PDF",
    "Ocena pierwszego OCR", "Znaki drugiego OCR", "Ocena drugiego OCR"],
  rows: report.coverage.map((row) => row.slice(0, 7)),
  widths: [82, 189, 98, 131, 135, 125, 129],
  height: 23,
});

workbook.recalculate();
const inspection = await workbook.inspect({
  kind: "table", range: "Sprawdzone cytaty!A5:I9", include: "values,formulas",
  tableMaxRows: 5, tableMaxCols: 9,
});
console.log(inspection.ndjson);
await fs.mkdir(path.dirname(filename), { recursive: true });
const file = await SpreadsheetFile.exportXlsx(workbook);
await file.save(filename);

if (previewDir) {
  for (const [sheet, range, basename] of [
    [evidence, "A1:I10", "cytaty"], [candidates, "A1:F9", "tropy"], [coverage, "A1:G13", "pokrycie"],
  ]) {
    const preview = await workbook.render({ sheetName: sheet.name, range, scale: 1, format: "png" });
    await fs.writeFile(path.join(previewDir, `${basename}.png`), new Uint8Array(await preview.arrayBuffer()));
  }
}
