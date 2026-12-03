#pragma once

/* The file system of a session a recording is made or played in (W921): the disk's FileSystem (xpp_fs.h) with the
   recording's say over a model's files. While a recording is made it tells the recorder every model file the core
   reads (W59a); while one plays it serves those files from the recording instead of the disk and keeps the replay's
   writes in the folders it allows (W59b, W786). Idle, every operation is the disk's. It is the JSON front end's
   (ProtocolSession holds it) and every Model of the client reads through it (Model::fs), so no file module keeps a hook
   for it. C++ only, namespace xpp::json. */

#include <string>
#include <string_view>

#include "xpp_fs.h"

namespace xpp::json {

class RecordingFileSystem final : public FileSystem {
public:
    /* called with the disk and the path after the core read a model's file (not the program's own: files::recordable) */
    using Observer = void (*)(FileSystem &disk, const std::string &path);
    /* the recording's file of that name: true with its bytes in *bytes (when not null), false for one it does not hold,
       which is then not there: nothing is read from the disk */
    using Server = bool (*)(const std::string &path, std::string *bytes);
    /* what files::replay_write_ok asks: may a write go to path (kind: what lies there now) */
    using WriteGuard = bool (*)(std::string_view path, bool opening, int kind);

    /* the disk every operation falls back to; the program's start gives it before the first load */
    void wrap(FileSystem &disk) { disk_ = &disk; }
    /* while set, observer is told of the reads; nullptr stops it */
    void observe(Observer observer) { observer_ = observer; }
    /* while set, a model's file the core reads is the server's, and a write must pass files::replay_write_ok with write
       (nullptr: scratch folders alone); stop_serving ends it */
    void serve(Server server, WriteGuard write = nullptr) { replay_ = {server, write}; }
    void stop_serving() { serve(nullptr); }
    /* a write the replay does not confine (the `file` command's put, which streams through no Sink) may go to path */
    bool write_allowed(std::string_view path, bool opening) const;

    Result<std::string> read(std::string where, std::string_view path, std::size_t limit) override;
    Result<std::string> read_range(std::string where, std::string_view path, std::size_t offset, std::size_t length) override;
    std::optional<std::string> read_within(std::string_view path, std::string_view folder,
                                           std::span<const std::string> allowed_outside, std::size_t limit) override;
    PathCheck resolve_path(std::string_view path, std::string_view folder) override { return disk_->resolve_path(path, folder); }
    Result<std::unique_ptr<Sink>> open_sink(std::string_view path, bool binary, const Place &at) override;
    Result<> check_destination(std::string_view path, const Place &at) override;
    bool destination_ok(std::string_view path) override { return disk_->destination_ok(path); }
    bool exists(std::string_view path) override;
    bool is_dir(std::string_view path) override { return disk_->is_dir(path); }
    Result<unsigned long long> size_of(std::string_view path) override { return disk_->size_of(path); }
    bool dir_writable(std::string_view dir) override { return disk_->dir_writable(dir); }
    int remove_file(std::string_view path) override { return disk_->remove_file(path); }
    Result<> move_file(std::string_view from, std::string_view to, const Place &at) override;
    Result<std::string> make_temp_dir(std::string_view model_folder) override { return disk_->make_temp_dir(model_folder); }
    void remove_temp_dir(std::string_view dir) override { disk_->remove_temp_dir(dir); }
    bool is_download(std::string_view path) override { return disk_->is_download(path); }
    void offer_download(std::string_view folder, std::string_view name) override { disk_->offer_download(folder, name); }
    Result<std::optional<std::string>> read_model_state(std::string_view where, std::string_view model_folder, std::string_view name,
                                                        std::size_t limit) override
    {
        return disk_->read_model_state(where, model_folder, name, limit);
    }
    Result<> write_model_state(std::string_view where, std::string_view model_folder, std::string_view name, std::string_view bytes) override
    {
        return disk_->write_model_state(where, model_folder, name, bytes);
    }
    std::string config_path(std::string_view name) override { return disk_->config_path(name); }
    Result<std::optional<std::string>> read_config(std::string_view where, std::string_view name, std::size_t limit) override
    {
        return disk_->read_config(where, name, limit);
    }
    Result<> write_config(std::string_view where, std::string_view name, std::string_view bytes) override
    {
        return disk_->write_config(where, name, bytes);
    }
    Result<> remove_config(std::string_view where, std::string_view name) override { return disk_->remove_config(where, name); }
    bool serving_reads() override { return replay_.read != nullptr; }
    std::string absolute(std::string_view path) override { return disk_->absolute(path); }
    std::string working_dir() override { return disk_->working_dir(); }
    int change_dir(std::string_view path) override { return disk_->change_dir(path); }

private:
    /* the recording holds this file's reads: the replay is serving and the file is a model's */
    bool served(std::string_view path) const;
    /* the recorder is told of a read of path */
    void observed(std::string_view path);
    /* a place the caller named is the system's own while reads are served: the recording's step is no model line */
    Place place_for(const Place &at) const { return replay_.read ? Place{} : at; }

    FileSystem *disk_ = nullptr;
    Observer observer_ = nullptr;
    struct Replay {
        Server read = nullptr;
        WriteGuard write = nullptr;
    } replay_;
};

} // namespace xpp::json
