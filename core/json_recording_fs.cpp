/* core/json_recording_fs.h's operations: the reads and writes a recording has a say in; the rest is the disk's. */
#include "json_recording_fs.h"

#include <algorithm>
#include <cerrno>

#include "xpp_files.h"
#include "xpp_path.h"
#include "xpp_text.h"

namespace xpp::json {

bool RecordingFileSystem::write_allowed(std::string_view path, bool opening) const
{
    return !replay_.read || files::replay_write_ok(path, opening, replay_.write);
}

bool RecordingFileSystem::served(std::string_view path) const { return replay_.read && files::recordable(path); }

void RecordingFileSystem::observed(std::string_view path)
{
    if (observer_ && files::recordable(path)) observer_(*disk_, std::string(path));
}

Result<std::string> RecordingFileSystem::read(std::string where, std::string_view path, std::size_t limit)
{
    if (!served(path)) {
        Result<std::string> bytes = disk_->read(std::move(where), path, limit);
        if (bytes) observed(path);
        return bytes;
    }
    std::string bytes;
    if (!replay_.read(std::string(path), &bytes)) {
        errno = ENOENT;
        return std::unexpected(files::open_error(std::move(where), path));
    }
    observed(path);
    if (bytes.size() > limit) return std::unexpected(files::open_error(std::move(where), path, xpp::format("is longer than {} bytes", limit)));
    return bytes;
}

Result<std::string> RecordingFileSystem::read_range(std::string where, std::string_view path, std::size_t offset, std::size_t length)
{
    if (!served(path)) {
        Result<std::string> bytes = disk_->read_range(std::move(where), path, offset, length);
        if (bytes) observed(path);
        return bytes;
    }
    std::string bytes;
    if (!replay_.read(std::string(path), &bytes)) {
        errno = ENOENT;
        return std::unexpected(files::open_error(std::move(where), path));
    }
    observed(path);
    return bytes.substr(std::min(offset, bytes.size()), length);
}

std::optional<std::string> RecordingFileSystem::read_within(std::string_view path, std::string_view folder,
                                                            std::span<const std::string> allowed_outside, std::size_t limit)
{
    if (!served(path)) {
        std::optional<std::string> bytes = disk_->read_within(path, folder, allowed_outside, limit);
        if (bytes) observed(path);
        return bytes;
    }
    /* the folder rule first, as the disk applies it, then the recording's copy */
    std::string bytes;
    if (!files::read_allowed(disk_->resolve_path(path, folder), allowed_outside) || !replay_.read(std::string(path), &bytes)) return std::nullopt;
    observed(path);
    if (bytes.size() > limit) return std::nullopt;
    return bytes;
}

Result<std::unique_ptr<Sink>> RecordingFileSystem::open_sink(std::string_view path, bool binary, const Place &at)
{
    if (!write_allowed(path, true)) return std::unexpected(files::write_error("save", path));
    return disk_->open_sink(path, binary, place_for(at));
}

Result<> RecordingFileSystem::check_destination(std::string_view path, const Place &at)
{
    Result<> checked = disk_->check_destination(path, place_for(at));
    /* a replay's path guard must stop the step before later commands run, even when the name was refused before a Sink could open it */
    if (!checked && replay_.read) files::replay_write_ok(path, true, replay_.write);
    return checked;
}

bool RecordingFileSystem::exists(std::string_view path)
{
    if (served(path) && replay_.read(std::string(path), nullptr)) return true;
    return disk_->exists(path);
}

Result<> RecordingFileSystem::move_file(std::string_view from, std::string_view to, const Place &at)
{
    if (!write_allowed(to, false)) return std::unexpected(files::write_error("save", to));
    return disk_->move_file(from, to, place_for(at));
}

} // namespace xpp::json
