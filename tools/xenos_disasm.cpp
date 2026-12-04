// Offline Xenos microcode disassembler (dev tool): the SDK's shader analyzer run outside the game.
//
//   xenos_disasm <file.fpo|file.vpo|file.bin> ...
//
// .fpo / .vpo: a compiled Skate shader (big-endian header; word 6 points at {u32, u32 microcode size}, the
// microcode is the file's last `size` bytes; tools: out/research/log084/ctab.py). .bin: raw microcode with a
// vs_/ps_ filename prefix (as src/skate3_shader_disasm.cpp). The disassembly goes to stdout.
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#include <rex/graphics/pipeline/shader/shader.h>
#include <rex/graphics/xenos.h>
#include <rex/string/buffer.h>

static uint32_t BigU32(const std::vector<char>& d, size_t at) {
  return (uint32_t(uint8_t(d[at])) << 24) | (uint32_t(uint8_t(d[at + 1])) << 16) |
         (uint32_t(uint8_t(d[at + 2])) << 8) | uint32_t(uint8_t(d[at + 3]));
}

int main(int argc, char** argv) {
  rex::string::StringBuffer buffer;
  for (int i = 1; i < argc; ++i) {
    const std::filesystem::path path(argv[i]);
    std::ifstream in(path, std::ios::binary);
    std::vector<char> bytes((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    const std::string ext = path.extension().string();
    const std::string name = path.filename().string();
    bool pixel = name.rfind("ps_", 0) == 0;
    size_t start = 0, size = bytes.size();
    if (ext == ".fpo" || ext == ".vpo") {
      pixel = ext == ".fpo";
      if (bytes.size() < 32) {
        std::fprintf(stderr, "%s: too small\n", argv[i]);
        continue;
      }
      const uint32_t h = BigU32(bytes, 24);
      if (h + 8 > bytes.size()) {
        std::fprintf(stderr, "%s: bad header\n", argv[i]);
        continue;
      }
      size = BigU32(bytes, h + 4);
      if (size > bytes.size() || size % 4) {
        std::fprintf(stderr, "%s: bad microcode size %zu\n", argv[i], size);
        continue;
      }
      start = bytes.size() - size;
    }
    rex::graphics::Shader shader(pixel ? rex::graphics::xenos::ShaderType::kPixel
                                       : rex::graphics::xenos::ShaderType::kVertex,
                                 0, reinterpret_cast<const uint32_t*>(bytes.data() + start), size / 4,
                                 std::endian::big);
    shader.AnalyzeUcode(buffer);
    std::printf("==== %s (%s, %zu dwords)\n%s\n", name.c_str(), pixel ? "pixel" : "vertex", size / 4,
                shader.ucode_disassembly().c_str());
  }
  return 0;
}
