/* xppautX --check (odex.h): a model or .anix read and validated in memory, its findings
   rendered as one JSON object for the front end to print, and the same findings shown
   in the log when a model is opened or converted. The conversion itself is
   odex_convert.cpp's; nothing here writes a file or prints. */
#include "odex.h"
#include "model_native.h"
#include "model_load.h"
#include "model_file_types.h"
#include "comline.h"
#include "xpp_fs.h"
#include "xpp_log.h"
#include "xpp_path.h"
#include "xpp_text.h"
#include "xpp_error.h"

#include <optional>
#include <string>
#include <vector>

namespace xpp::odex {

CheckReport check_file(FileSystem &fs, const ModelLoader &loader, const std::string &file, const LoadServices &services)
{
  std::vector<Diagnostic> diagnostics;
  std::optional<Error> error;
  LogCapture capture;
  if (is_odex(file) || files::has_extension(file, ".anix")) {
    const Result<CommandLine> line = parse_command_line({"xppautX", file});
    /* a loaded model is compiled as a load does, which says what the compiler warns of and finds its
       independent subsystems (W433), reported when there are several */
    const auto compiled = [&](const SessionParts &s) -> std::optional<Error> {
      const Result<std::vector<Error>> warnings = compile_loaded(s);
      if (!warnings) return warnings.error();
      for (const Error &warning : *warnings) diagnostics.push_back({warning.place, "compile", "warning", warning.what});
      if (has_subsystems(s)) diagnostics.push_back({Place{file}, "subsystems", "info", describe_subsystems(s)});
      return std::nullopt;
    };
    const Result<> loaded = line ? loader.inspect(fs, *line, loader.read_odex, compiled, nullptr, &services) : std::unexpected(line.error());
    if (!loaded) error = loaded.error();
  } else {
    const Result<std::string> converted = convert_text(fs, loader, file, &diagnostics, nullptr, DeclinedRename::report, &services);
    if (!converted) error = converted.error();
  }
  capture.clear();
  if (error) diagnostics.push_back({error->place, "load-error", "error", error->what});
  std::string json = "{\"file\":";
  json_append_string(json, file);
  json += ",\"diagnostics\":[";
  bool warning = false, first = true;
  for (const Diagnostic &d : diagnostics) {
    if (!first) json += ',';
    first = false;
    warning = warning || d.severity == "warning";
    json += "{\"file\":";
    json_append_string(json, d.place.file);
    json += xpp::format(",\"line\":{},\"col\":{},\"source\":", d.place.line, d.place.col);
    json_append_string(json, d.place.source);
    json += ",\"id\":";
    json_append_string(json, d.id);
    json += ",\"severity\":";
    json_append_string(json, d.severity);
    json += ",\"message\":";
    json_append_string(json, d.message);
    json += '}';
  }
  json += "]}\n";
  return CheckReport{std::move(json), error ? 2 : warning ? 1 : 0};
}

void show_diagnostics(const std::vector<Diagnostic> &diagnostics)
{
  for (const Diagnostic &d : diagnostics) {
    const std::string message = Error{"check", d.message, d.place}.text();
    xpp::log(XPP_LOG_WARN, "{} [{}: {}]\n", message, d.severity, d.id);
  }
}

} // namespace xpp::odex
