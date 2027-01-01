using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.VisualBasic.FileIO;

// Microsoft .NET extraction adapter: preserve exact field values, record ordinals
// and original SHA-256 digests. No corrections or live enterprise access here.
if (args.Length != 2)
{
    Console.Error.WriteLine("Usage: DataTrust.Extractor <synthetic-csv-directory> <stage.json>");
    return 2;
}

string[] expected = ["source_system", "order_id", "line_no", "sku", "quantity",
                     "unit_price", "currency", "status", "order_date"];
try
{
    var files = new List<object>();
    var paths = Directory.EnumerateFiles(args[0], "*.csv")
        .OrderBy(p => Path.GetFileName(p), StringComparer.Ordinal).ToArray();
    if (paths.Length == 0)
        throw new InvalidDataException("No CSV inputs found.");

    foreach (var path in paths)
    {
        byte[] raw = File.ReadAllBytes(path);
        var digest = Convert.ToHexString(SHA256.HashData(raw)).ToLowerInvariant();
        // UTF-8 (optional BOM); reject invalid byte sequences instead of replacing characters.
        using var parser = new TextFieldParser(new MemoryStream(raw), new UTF8Encoding(false, true), true);
        parser.TextFieldType = FieldType.Delimited;
        parser.SetDelimiters(",");
        parser.HasFieldsEnclosedInQuotes = true;
        parser.TrimWhiteSpace = false;
        var header = parser.ReadFields() ?? throw new InvalidDataException($"Missing header: {path}");
        if (!header.SequenceEqual(expected, StringComparer.Ordinal))
            throw new InvalidDataException($"Unexpected header: {path}");

        var rows = new List<Dictionary<string, string>>();
        while (!parser.EndOfData)
        {
            var fields = parser.ReadFields() ?? throw new InvalidDataException($"Missing record: {path}");
            if (fields.Length != expected.Length)
                throw new InvalidDataException($"Malformed record in {path} at line {parser.LineNumber}");
            rows.Add(expected.Zip(fields).ToDictionary(p => p.First, p => p.Second, StringComparer.Ordinal));
        }
        files.Add(new { file_name = Path.GetFileName(path), sha256 = digest, rows });
    }

    var output = Path.GetFullPath(args[1]);
    Directory.CreateDirectory(Path.GetDirectoryName(output)!);
    var temporary = output + ".tmp";
    File.WriteAllText(temporary, JsonSerializer.Serialize(new { schema_version = 1, files },
                       new JsonSerializerOptions { WriteIndented = true }), new UTF8Encoding(false));
    File.Move(temporary, output, overwrite: true);
    Console.WriteLine($"Staged {files.Count} source files to {output}");
    return 0;
}
catch (Exception ex)
{
    Console.Error.WriteLine($"Extraction failed: {ex.Message}");
    return 1;
}
