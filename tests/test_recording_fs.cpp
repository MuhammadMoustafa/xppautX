/* W921: a recording's say over a model's files is a FileSystem wrapped round the disk's (json_recording_fs.h), not a hook in
   the files module: it tells the recorder what the core read, serves a replay's reads from the recording and keeps its
   writes to the folders it allows. Idle, it is the disk's. */
#include "xpptest.h"
#include "json_recording_fs.h"
#include "xpp_files.h"
#include "xpp_fs_local.h"
#include "xpp_io.h"

#include <filesystem>
#include <string>
#include <unistd.h>
#include <vector>

namespace {

/* what the observer was told, in order (the one test's) */
std::vector<std::string> told;
void tell(xpp::FileSystem &disk, const std::string &path)
{
    /* the observer may read the file itself through the disk: that is no read of the wrapper's */
    const xpp::Result<std::string> bytes = disk.read("test", path, 1000);
    told.push_back(path + (bytes ? "=" + *bytes : "?"));
}

/* the recording holds one file, held.txt, and says what was asked */
std::vector<std::string> asked;
bool serve_held(const std::string &path, std::string *bytes)
{
    asked.push_back(path);
    if (xpp::files::split_path(path).second != "held.txt") return false;
    if (bytes) *bytes = "from the recording";
    return true;
}

} // namespace

TEST_CASE("test_recording_fs")
{
    /* a plain folder: the program's scratch folders are never recorded or served */
    struct Folder {
        std::string path = (std::filesystem::temp_directory_path() / ("xpp-recording-fs-" + std::to_string(getpid()))).string();
        Folder() { std::filesystem::create_directories(path); }
        ~Folder() { std::filesystem::remove_all(path); }
    } t;
    xpp::LocalFileSystem disk;
    xpp::json::RecordingFileSystem fs;
    fs.wrap(disk);
    const std::string held = t.path + "/held.txt", other = t.path + "/other.txt";
    /* both files are written through the disk's sinks */
    for (const auto &[path, text] : {std::pair{held, "on the disk"}, std::pair{other, "other on the disk"}}) {
        auto sink = disk.open_sink(path, true, {});
        CHECK(sink.has_value());
        if (sink) CHECK((*sink)->write(text).has_value() && (*sink)->commit().has_value());
    }

    /* idle: the disk's own */
    CHECK(!fs.serving_reads());
    CHECK(fs.read("test", held, 1000).value_or("") == "on the disk");
    CHECK(fs.exists(held) && !fs.exists(t.path + "/none.txt"));
    CHECK(told.empty());

    /* recording: each read of a model's file is told, once, with the disk to read it from; a file of the program's is not */
    fs.observe(tell);
    CHECK(fs.read("test", held, 1000).value_or("") == "on the disk");
    CHECK(fs.read_range("test", other, 2, 5).value_or("") == "her o");
    CHECK(fs.read_within(held, t.path, {}, 1000).value_or("") == "on the disk");
    CHECK(fs.read_within(held, t.path + "/elsewhere", {}, 1000).has_value() == false); /* outside the folder: refused, and not told */
    CHECK(!fs.read("test", t.path + "/none.txt", 1000).has_value());
    CHECK(told.size() == 3 && told[0] == held + "=on the disk" && told[1] == other + "=other on the disk" && told[2] == told[0]);
    const std::string program_file = xpp::files::join(xpp::files::join(t.path, xpp::files::MODEL_STATE_FOLDER), "x.txt");
    CHECK(!xpp::files::recordable(program_file));
    fs.observe(nullptr);
    told.clear();
    CHECK(fs.read("test", held, 1000).has_value() && told.empty());

    /* playing: the recording's file stands in for the disk's, a file it does not hold is not there, whatever the disk has */
    fs.serve(serve_held);
    CHECK(fs.serving_reads());
    CHECK(fs.read("test", held, 1000).value_or("") == "from the recording");
    CHECK(fs.read("test", held, 5).error().what.find("longer than 5") != std::string::npos);
    CHECK(fs.read_range("test", held, 5, 3).value_or("") == "the");
    CHECK(fs.read_range("test", held, 500, 3).value_or("x").empty());
    CHECK(!fs.read("test", other, 1000).has_value()); /* on the disk, not in the recording */
    CHECK(fs.exists(held) && fs.exists(other)); /* a file the recording lacks is asked of the disk: it may be about to be written */
    CHECK(fs.read_within(held, t.path, {}, 1000).value_or("") == "from the recording");
    CHECK(!fs.read_within(held, t.path, {}, 4).has_value());
    CHECK(!fs.read_within(held, t.path + "/elsewhere", {}, 1000).has_value()); /* the folder rule holds for a served file too */
    /* the program's own files are never served: the disk's (the folder's settings, here absent) */
    asked.clear();
    CHECK(!fs.read("test", program_file, 1000).has_value() && asked.empty());

    /* a replay writes only in scratch folders: a sink elsewhere is refused with the disk's file untouched, and a move onto a file likewise */
    const std::string scratch = xpp::files::make_temp_dir().value_or(std::string());
    CHECK(!scratch.empty());
    CHECK(!fs.open_sink(other, true, {}).has_value());
    CHECK(!fs.move_file(held, other, {}).has_value());
    CHECK(disk.read("test", other, 1000).value_or("") == "other on the disk");
    auto inside = fs.open_sink(scratch + "/run.dat", true, {});
    CHECK(inside.has_value());
    if (inside) CHECK((*inside)->write("out").has_value() && (*inside)->commit().has_value());
    CHECK(disk.read("test", scratch + "/run.dat", 100).value_or("") == "out");
    CHECK(fs.read("test", scratch + "/run.dat", 100).value_or("") == "out"); /* a scratch file is the disk's, never served */
    xpp::files::remove_temp_dir(scratch);

    /* the replay ends: the disk's again */
    fs.stop_serving();
    CHECK(!fs.serving_reads());
    CHECK(fs.read("test", other, 1000).value_or("") == "other on the disk");
    auto again = fs.open_sink(other, true, {});
    CHECK(again.has_value());
    if (again) (*again)->abort();
    TEST_REPORT("recording file system");
}
