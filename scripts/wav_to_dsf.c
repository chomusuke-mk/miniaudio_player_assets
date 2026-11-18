#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

static void write_le32(FILE *f, uint32_t v) {
    uint8_t b[4] = {
        (uint8_t)(v & 0xFF),
        (uint8_t)((v >> 8) & 0xFF),
        (uint8_t)((v >> 16) & 0xFF),
        (uint8_t)((v >> 24) & 0xFF)
    };
    fwrite(b, 1, 4, f);
}

static void write_le64(FILE *f, uint64_t v) {
    uint8_t b[8];
    for (int i = 0; i < 8; ++i) b[i] = (uint8_t)((v >> (i * 8)) & 0xFF);
    fwrite(b, 1, 8, f);
}

static uint32_t read_le32(const uint8_t *b) {
    return (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

static uint16_t read_le16(const uint8_t *b) {
    return (uint16_t)b[0] | ((uint16_t)b[1] << 8);
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "Usage: %s <input_44100_pcm16.wav> <output.dsf>\n", argv[0]);
        return 1;
    }

    FILE *fin = fopen(argv[1], "rb");
    if (!fin) {
        perror("fopen input");
        return 1;
    }

    uint8_t hdr[12];
    if (fread(hdr, 1, 12, fin) != 12 || memcmp(hdr, "RIFF", 4) != 0 || memcmp(hdr + 8, "WAVE", 4) != 0) {
        fprintf(stderr, "Invalid WAV header\n");
        fclose(fin);
        return 1;
    }

    uint16_t channels = 0;
    uint32_t sample_rate = 0;
    uint16_t bits_per_sample = 0;
    uint32_t data_bytes = 0;
    long data_offset = 0;

    uint8_t chdr[8];
    while (fread(chdr, 1, 8, fin) == 8) {
        uint32_t sz = read_le32(chdr + 4);
        if (memcmp(chdr, "fmt ", 4) == 0 && sz >= 16) {
            uint8_t fmt[16];
            if (fread(fmt, 1, 16, fin) != 16) break;
            channels = read_le16(fmt + 2);
            sample_rate = read_le32(fmt + 4);
            bits_per_sample = read_le16(fmt + 14);
            if (sz > 16) fseek(fin, (long)(sz - 16), SEEK_CUR);
        } else if (memcmp(chdr, "data", 4) == 0) {
            data_offset = ftell(fin);
            data_bytes = sz;
            break;
        } else {
            fseek(fin, (long)sz, SEEK_CUR);
        }
        if (sz & 1) fseek(fin, 1, SEEK_CUR);
    }

    if ((channels != 1 && channels != 2) || sample_rate != 44100 || bits_per_sample != 16 || data_bytes == 0) {
        fprintf(stderr, "Expected 44100 Hz 16-bit mono/stereo WAV, got %u Hz %u-bit %u ch\n",
                sample_rate, bits_per_sample, channels);
        fclose(fin);
        return 1;
    }

    size_t frame_bytes = (size_t)channels * 2;
    size_t num_frames = data_bytes / frame_bytes;
    int16_t *pcm = (int16_t *)malloc(num_frames * frame_bytes);
    if (!pcm) {
        fclose(fin);
        return 1;
    }
    fseek(fin, data_offset, SEEK_SET);
    if (fread(pcm, frame_bytes, num_frames, fin) != num_frames) {
        free(pcm);
        fclose(fin);
        return 1;
    }
    fclose(fin);

    const uint64_t oversample = 64;
    const uint64_t raw_sample_rate = 2822400ULL;
    const uint64_t bspc = 4096ULL;
    const uint64_t samples_per_block = bspc * 8ULL; /* 32768 bits per channel */
    uint64_t total_dsd_samples = (uint64_t)num_frames * oversample;
    uint64_t num_blocks = (total_dsd_samples + samples_per_block - 1) / samples_per_block;

    FILE *fout = fopen(argv[2], "wb");
    if (!fout) {
        perror("fopen output");
        free(pcm);
        return 1;
    }

    uint64_t data_chunk_size = 12ULL + num_blocks * (uint64_t)channels * bspc;
    uint64_t total_file_size = 28ULL + 52ULL + data_chunk_size;

    /* 'DSD ' chunk (28 bytes) */
    fwrite("DSD ", 1, 4, fout);
    write_le64(fout, 28ULL);
    write_le64(fout, total_file_size);
    write_le64(fout, 0ULL);

    /* 'fmt ' chunk (52 bytes) */
    fwrite("fmt ", 1, 4, fout);
    write_le64(fout, 52ULL);
    write_le32(fout, 1U);              /* format_version */
    write_le32(fout, 0U);              /* format_id: DSD raw */
    write_le32(fout, (uint32_t)channels); /* channel_type: 1=mono, 2=stereo */
    write_le32(fout, (uint32_t)channels); /* channel_num */
    write_le32(fout, (uint32_t)raw_sample_rate);
    write_le32(fout, 1U);              /* bits_per_sample: 1 (LSB first) */
    write_le64(fout, total_dsd_samples);
    write_le32(fout, (uint32_t)bspc);
    write_le32(fout, 0U);              /* reserved */

    /* 'data' chunk header (12 bytes) */
    fwrite("data", 1, 4, fout);
    write_le64(fout, data_chunk_size);

    /* 2nd-order Sigma-Delta modulator states per channel */
    double e1[2] = { 0.0, 0.0 };
    double e2[2] = { 0.0, 0.0 };
    uint8_t *blk[2] = { (uint8_t *)malloc(bspc), (uint8_t *)malloc(bspc) };

    for (uint64_t b = 0; b < num_blocks; ++b) {
        for (int ch = 0; ch < channels; ++ch) memset(blk[ch], 0, bspc);
        uint64_t pcm_start = (b * samples_per_block) / oversample;
        uint64_t frames_in_block = samples_per_block / oversample;

        for (uint64_t f = 0; f < frames_in_block; ++f) {
            uint64_t idx = pcm_start + f;
            uint64_t next_idx = idx + 1;
            double s0[2] = { 0.0, 0.0 }, s1[2] = { 0.0, 0.0 };
            for (int ch = 0; ch < channels; ++ch) {
                if (idx < num_frames) {
                    s0[ch] = ((double)pcm[idx * channels + ch] / 32768.0) * 0.50;
                }
                s1[ch] = (next_idx < num_frames)
                    ? ((double)pcm[next_idx * channels + ch] / 32768.0) * 0.50
                    : s0[ch];
            }

            for (int ch = 0; ch < channels; ++ch) {
                for (uint64_t k = 0; k < oversample; ++k) {
                    double frac = (double)k / (double)oversample;
                    double x = s0[ch] + (s1[ch] - s0[ch]) * frac;
                    double u = x + 1.8 * e1[ch] - 0.85 * e2[ch];
                    int bit = (u >= 0.0) ? 1 : 0;
                    double q = bit ? 1.0 : -1.0;
                    double err = u - q;
                    if (err > 1.5) err = 1.5;
                    if (err < -1.5) err = -1.5;
                    e2[ch] = e1[ch];
                    e1[ch] = err;

                    uint64_t bit_pos = f * oversample + k;
                    if (bit) {
                        blk[ch][bit_pos >> 3] |= (uint8_t)(1U << (bit_pos & 7U));
                    }
                }
            }
        }
        for (int ch = 0; ch < channels; ++ch) fwrite(blk[ch], 1, bspc, fout);
    }

    free(blk[0]);
    free(blk[1]);
    free(pcm);
    fclose(fout);
    return 0;
}
