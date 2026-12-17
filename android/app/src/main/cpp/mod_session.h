#pragma once
// Both the battle scheduler and story player read the local server's journal.
// Accept only the numeric profile key emitted by the server, never a pack path.
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>

namespace reincomp::local {
inline std::string read(const std::filesystem::path &file,size_t limit) {
    std::ifstream input(file,std::ios::binary|std::ios::ate);
    if (!input || input.tellg()<=0 || uint64_t(input.tellg())>limit) return {};
    std::string result(size_t(input.tellg()),'\0');
    input.seekg(0);
    if (!input.read(result.data(),std::streamsize(result.size()))) return {};
    return result;
}
inline std::string signedIn(const std::filesystem::path &folder) {
    if (folder.empty()) return {};
    auto key=read(folder/"external-current",40);
    auto split=key.find('-');
    if (!split || split==std::string::npos || split+1==key.size() || key[0]=='0' ||
        key.find('-',split+1)!=std::string::npos || key.find_first_not_of("0123456789-")!=std::string::npos) return {};
    return key;
}
inline int activeQuest(const std::filesystem::path &folder) {
    auto key=signedIn(folder);
    if (key.empty()) return 0;
    std::istringstream entries(read(folder/("external-"+key+".events"),32768));
    int64_t serial=0,last=0;
    int code,quest,active=0;
    while (!(entries>>std::ws).eof()) {
        if (!(entries>>serial>>code>>quest) || serial<=last || code<1 || code>4 || quest<1) return 0;
        last=serial;
        active=code==1?quest:0;
    }
    return active;
}
} // namespace reincomp::local
