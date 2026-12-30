#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void write_be16(FILE *f, uint16_t v) {
    uint8_t b[2] = {
        (uint8_t)((v >> 8) & 0xFF),
        (uint8_t)(v & 0xFF)
    };
    fwrite(b, 1, 2, f);
}

static void write_be32(FILE *f, uint32_t v) {
    uint8_t b[4] = {
        (uint8_t)((v >> 24) & 0xFF),
        (uint8_t)((v >> 16) & 0xFF),
        (uint8_t)((v >> 8) & 0xFF),
        (uint8_t)(v & 0xFF)
    };
    fwrite(b, 1, 4, f);
}

static void write_be64(FILE *f, uint64_t v) {
    uint8_t b[8];
    for (int i = 0; i < 8; ++i) {
        b[i] = (uint8_t)((v >> ((7 - i) * 8)) & 0xFF);
    }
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
        fprintf(stderr, "Usage: %s <input_44100_pcm16.wav> <output.dff>\n", argv[0]);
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

    const uint64_t oversample = 64ULL;
    const uint32_t raw_sample_rate = 2822400U;
    const uint64_t bytes_per_pcm_frame = oversample / 8ULL; /* 8 DSD bytes per channel per PCM frame */
    const uint64_t total_dsd_bytes_per_ch = ((uint64_t)num_frames * oversample + 7ULL) / 8ULL;
    const uint64_t dsd_payload_size = total_dsd_bytes_per_ch * (uint64_t)channels;
    const uint64_t dsd_pad = dsd_payload_size & 1ULL;

    const uint64_t fver_size = 4ULL;
    const uint64_t fs_size = 4ULL;
    const uint64_t chnl_size = 2ULL + 4ULL * (uint64_t)channels;
    const char *cmpr_name = "not compressed";
    const uint8_t cmpr_name_len = 14U;
    const uint64_t cmpr_size = 4ULL + 1ULL + (uint64_t)cmpr_name_len; /* 19 bytes */
    const uint64_t cmpr_pad = cmpr_size & 1ULL; /* 1 pad byte */
    const uint64_t prop_size = 4ULL /* "SND " */
        + (12ULL + fs_size)
        + (12ULL + chnl_size)
        + (12ULL + cmpr_size + cmpr_pad);
    const uint64_t form_size = 4ULL /* "DSD " */
        + (12ULL + fver_size)
        + (12ULL + prop_size)
        + (12ULL + dsd_payload_size + dsd_pad);

    FILE *fout = fopen(argv[2], "wb");
    if (!fout) {
        perror("fopen output");
        free(pcm);
        return 1;
    }

    /* 'FRM8' container header + 'DSD ' form type */
    fwrite("FRM8", 1, 4, fout);
    write_be64(fout, form_size);
    fwrite("DSD ", 1, 4, fout);

    /* 'FVER' format version chunk: DSDIFF v1.5.0.0 */
    fwrite("FVER", 1, 4, fout);
    write_be64(fout, fver_size);
    write_be32(fout, 0x01050000U);

    /* 'PROP' property chunk with 'SND ' type */
    fwrite("PROP", 1, 4, fout);
    write_be64(fout, prop_size);
    fwrite("SND ", 1, 4, fout);

    /* 'FS  ' sample rate sub-chunk */
    fwrite("FS  ", 1, 4, fout);
    write_be64(fout, fs_size);
    write_be32(fout, raw_sample_rate);

    /* 'CHNL' channel sub-chunk (omit 'LSCO' for mono so no stereo mask is emitted) */
    fwrite("CHNL", 1, 4, fout);
    write_be64(fout, chnl_size);
    write_be16(fout, channels);
    if (channels == 1) {
        fwrite("C   ", 1, 4, fout);
    } else {
        fwrite("SLFT", 1, 4, fout);
        fwrite("SRGT", 1, 4, fout);
    }

    /* 'CMPR' compression sub-chunk (odd size 19 + 1 pad byte) */
    fwrite("CMPR", 1, 4, fout);
    write_be64(fout, cmpr_size);
    fwrite("DSD ", 1, 4, fout);
    fwrite(&cmpr_name_len, 1, 1, fout);
    fwrite(cmpr_name, 1, cmpr_name_len, fout);
    if (cmpr_pad) {
        uint8_t zero = 0;
        fwrite(&zero, 1, 1, fout);
    }

    /* 'DSD ' sound data chunk */
    fwrite("DSD ", 1, 4, fout);
    write_be64(fout, dsd_payload_size);

    /* 2nd-order Sigma-Delta modulator states per channel, MSB-first byte-interleaved output */
    double e1[2] = { 0.0, 0.0 };
    double e2[2] = { 0.0, 0.0 };
    const size_t chunk_pcm_frames = 4096;
    const size_t out_buf_cap = chunk_pcm_frames * (size_t)bytes_per_pcm_frame * (size_t)channels;
    uint8_t *out_buf = (uint8_t *)malloc(out_buf_cap);
    if (!out_buf) {
        free(pcm);
        fclose(fout);
        return 1;
    }

    for (size_t start = 0; start < num_frames; start += chunk_pcm_frames) {
        size_t count = num_frames - start;
        if (count > chunk_pcm_frames) count = chunk_pcm_frames;
        size_t out_bytes = count * (size_t)bytes_per_pcm_frame * (size_t)channels;
        memset(out_buf, 0, out_bytes);

        for (size_t f = 0; f < count; ++f) {
            size_t idx = start + f;
            size_t next_idx = idx + 1;
            double s0[2] = { 0.0, 0.0 }, s1[2] = { 0.0, 0.0 };
            for (int ch = 0; ch < channels; ++ch) {
                s0[ch] = ((double)pcm[idx * channels + ch] / 32768.0) * 0.50;
                s1[ch] = (next_idx < num_frames)
                    ? ((double)pcm[next_idx * channels + ch] / 32768.0) * 0.50
                    : s0[ch];
            }

            size_t frame_byte_base = f * (size_t)bytes_per_pcm_frame * (size_t)channels;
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

                    if (bit) {
                        size_t byte_idx = (size_t)(k >> 3);
                        size_t out_idx = frame_byte_base + byte_idx * (size_t)channels + (size_t)ch;
                        /* DSDIFF packs PDM bits MSB-first */
                        out_buf[out_idx] |= (uint8_t)(1U << (7U - (k & 7U)));
                    }
                }
            }
        }

        if (fwrite(out_buf, 1, out_bytes, fout) != out_bytes) {
            perror("fwrite dsd payload");
            free(out_buf);
            free(pcm);
            fclose(fout);
            return 1;
        }
    }

    if (dsd_pad) {
        uint8_t zero = 0;
        fwrite(&zero, 1, 1, fout);
    }

    free(out_buf);
    free(pcm);
    fclose(fout);
    return 0;
}
