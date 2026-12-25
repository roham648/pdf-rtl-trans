#define _POSIX_C_SOURCE 200809L

#include <ctype.h>
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <cairo.h>
#include <fontconfig/fcfreetype.h>
#include <fontconfig/fontconfig.h>
#include <pango/pangocairo.h>
#include <pango/pangofc-fontmap.h>

/* ============================================================================
 * Configuration & Runtime State
 * ========================================================================== */

#define RTL_MAX_SURFACE_DIM 16384
#ifdef HAVE_FONTCONFIG
#include <fontconfig/fontconfig.h>
#endif

static char *g_font_family = NULL;
static int g_initialized = 0;

void rtl_shutdown(void);

/* ============================================================================
 * Memory & Helpers
 * ========================================================================== */

static void set_error(const char *message) {
    if (message) fprintf(stderr, "rtl: %s\n", message);
}

static int clamp_int(int value, int min_val, int max_val) {
    if (value < min_val) return min_val;
    if (value > max_val) return max_val;
    return value;
}

static char *copy_trimmed_line(const char *text, int start, int length) {
    if (!text || start < 0 || length < 0) return NULL;

    const char *begin = text + start;
    size_t n = (size_t)length;

    while (n > 0 && (begin[n - 1] == '\n' || begin[n - 1] == '\r' ||
                     begin[n - 1] == ' '  || begin[n - 1] == '\t')) {
        n--;
    }
    while (n > 0 && (*begin == ' ' || *begin == '\t' ||
                     *begin == '\n' || *begin == '\r')) {
        begin++;
        n--;
    }

    char *result = (char *)malloc(n + 1);
    if (!result) return NULL;
    if (n) memcpy(result, begin, n);
    result[n] = '\0';
    return result;
}

void rtl_free_lines(char **lines, int count) {
    if (!lines) return;
    for (int i = 0; i < count; i++) free(lines[i]);
    free(lines);
}

/* ============================================================================
 * Lifecycle
 * ========================================================================== */

int rtl_init(const char *font_path) {
    if (!font_path || !font_path[0]) {
        set_error("font path is empty");
        return -1;
    }

    if (g_initialized) rtl_shutdown();

    FcConfig *config = FcConfigGetCurrent();
    if (!config) {
        set_error("Fontconfig has no active configuration");
        return -2;
    }

    if (!FcConfigAppFontAddFile(config, (const FcChar8 *)font_path)) {
        fprintf(stderr, "rtl: could not register font file: %s\n", font_path);
        return -3;
    }
    FcConfigBuildFonts(config);

    int face_count = 0;
    FcPattern *pattern = FcFreeTypeQuery((const FcChar8 *)font_path,
                                         0, NULL, &face_count);
    if (pattern) {
        FcChar8 *family = NULL;
        if (FcPatternGetString(pattern, FC_FAMILY, 0, &family) == FcResultMatch && family) {
            g_font_family = strdup((const char *)family);
        }
        FcPatternDestroy(pattern);
    }

    if (!g_font_family) g_font_family = strdup("Sans");
    if (!g_font_family) {
        set_error("out of memory while storing font family");
        return -4;
    }

    PangoFontMap *font_map = pango_cairo_font_map_get_default();
    if (font_map && PANGO_IS_FC_FONT_MAP(font_map)) {
        pango_fc_font_map_config_changed(PANGO_FC_FONT_MAP(font_map));
    }

    g_initialized = 1;
    return 0;
}

void rtl_shutdown(void) {
    free(g_font_family);
    g_font_family = NULL;
    g_initialized = 0;
}

/* ============================================================================
 * Layout, Measuring & Wrapping
 * ========================================================================== */

static PangoLayout *create_layout(const char *text,
                                  double font_size,
                                  int max_width,
                                  int single_paragraph) {
    if (!g_initialized || !text || font_size <= 0.0 || !isfinite(font_size)) return NULL;

    PangoFontMap *font_map = pango_cairo_font_map_get_default();
    if (!font_map) return NULL;

    PangoContext *context = pango_font_map_create_context(font_map);
    if (!context) return NULL;

    pango_context_set_base_dir(context, PANGO_DIRECTION_RTL);
    pango_context_set_language(context, pango_language_from_string("fa"));

    PangoLayout *layout = pango_layout_new(context);
    g_object_unref(context);
    if (!layout) return NULL;

    PangoFontDescription *description = pango_font_description_new();
    pango_font_description_set_family(description,
                                      g_font_family ? g_font_family : "Sans");
    pango_font_description_set_absolute_size(description,
                                             font_size * PANGO_SCALE);
    pango_layout_set_font_description(layout, description);
    pango_font_description_free(description);

    pango_layout_set_auto_dir(layout, FALSE);
    pango_layout_set_alignment(layout, PANGO_ALIGN_RIGHT);
    pango_layout_set_wrap(layout, PANGO_WRAP_WORD_CHAR);
    pango_layout_set_spacing(layout, 0);
    pango_layout_set_single_paragraph_mode(layout, single_paragraph ? TRUE : FALSE);

    if (max_width > 0) {
        int clamped_width = clamp_int(max_width, 1, RTL_MAX_SURFACE_DIM);
        pango_layout_set_width(layout, clamped_width * PANGO_SCALE);
    } else {
        pango_layout_set_width(layout, -1);
    }

    pango_layout_set_text(layout, text, -1);
    return layout;
}

int rtl_measure(const char *text, double font_size, double *out_width) {
    if (!out_width) return -1;
    *out_width = 0.0;
    if (!g_initialized || !text) return -2;

    PangoLayout *layout = create_layout(text, font_size, 0, 1);
    if (!layout) return -3;

    int width = 0;
    int height = 0;
    pango_layout_get_pixel_size(layout, &width, &height);
    *out_width = (double)width;
    g_object_unref(layout);
    return 0;
}

int rtl_wrap(const char *text, double font_size, double max_width,
             char ***out_lines, int *out_count) {
    if (!out_lines || !out_count) return -1;
    *out_lines = NULL;
    *out_count = 0;

    if (!g_initialized || !text || font_size <= 0.0 || max_width <= 0.0) return -2;
    if (!text[0]) return 0;

    int width = (int)floor(max_width + 0.5);
    if (width < 1) width = 1;

    PangoLayout *layout = create_layout(text, font_size, width, 0);
    if (!layout) return -3;

    int pango_count = pango_layout_get_line_count(layout);
    if (pango_count <= 0) {
        g_object_unref(layout);
        return 0;
    }

    char **lines = (char **)calloc((size_t)pango_count, sizeof(char *));
    if (!lines) {
        g_object_unref(layout);
        return -4;
    }

    int count = 0;
    for (int i = 0; i < pango_count; i++) {
        PangoLayoutLine *line = pango_layout_get_line_readonly(layout, i);
        if (!line) continue;

        char *part = copy_trimmed_line(text, line->start_index, line->length);
        if (!part) {
            rtl_free_lines(lines, count);
            g_object_unref(layout);
            return -4;
        }

        if (part[0]) lines[count++] = part;
        else free(part);
    }

    g_object_unref(layout);

    if (count == 0) {
        free(lines);
        lines = NULL;
    }

    *out_lines = lines;
    *out_count = count;
    return 0;
}

double rtl_fit_font(const char *text, int box_width, int box_height,
                    char ***out_lines, int *out_count,
                    double min_font, double max_font) {
    if (!out_lines || !out_count) return 0.0;
    *out_lines = NULL;
    *out_count = 0;

    if (!g_initialized || !text || !text[0] || box_width <= 0 || box_height <= 0) {
        return 0.0;
    }
    if (!isfinite(min_font) || min_font < 4.0) min_font = 4.0;
    if (!isfinite(max_font) || max_font < min_font) max_font = min_font;

    int low = (int)ceil(min_font);
    int high = (int)floor(max_font);
    if (high > box_height * 2) high = box_height * 2;
    if (high < low) high = low;

    int best_size = 0;
    while (low <= high) {
        int middle = low + (high - low) / 2;
        PangoLayout *layout = create_layout(text, (double)middle, box_width, 0);
        if (!layout) break;

        int measured_width = 0;
        int measured_height = 0;
        pango_layout_get_pixel_size(layout, &measured_width, &measured_height);
        g_object_unref(layout);

        if (measured_width <= box_width && measured_height <= box_height) {
            best_size = middle;
            low = middle + 1;
        } else {
            high = middle - 1;
        }
    }

    if (best_size == 0) {
        for (int candidate = (int)floor(min_font); candidate >= 4; candidate--) {
            PangoLayout *layout = create_layout(text, (double)candidate, box_width, 0);
            if (!layout) break;
            int mw = 0, mh = 0;
            pango_layout_get_pixel_size(layout, &mw, &mh);
            g_object_unref(layout);
            best_size = candidate;
            if (mw <= box_width && mh <= box_height) break;
        }
        if (best_size == 0) best_size = 4;
    }

    if (rtl_wrap(text, (double)best_size, (double)box_width,
                 out_lines, out_count) != 0) {
        *out_lines = NULL;
        *out_count = 0;
        return 0.0;
    }

    return (double)best_size;
}

/* ============================================================================
 * Rendering
 * ========================================================================== */

int rtl_render(uint8_t *rgb, int img_width, int img_height, int stride,
               const char *text, double font_size,
               int x_right, int y_top, int box_width, int box_height,
               int red, int green, int blue) {
    if (!g_initialized || !rgb || !text || !text[0]) return -1;
    if (img_width <= 0 || img_height <= 0 || stride < img_width * 3 ||
        box_width <= 0 || box_height <= 0 ||
        box_width > RTL_MAX_SURFACE_DIM || box_height > RTL_MAX_SURFACE_DIM ||
        font_size <= 0.0 || !isfinite(font_size)) return -2;

    cairo_surface_t *mask_surface = cairo_image_surface_create(
        CAIRO_FORMAT_A8, box_width, box_height);
    if (!mask_surface || cairo_surface_status(mask_surface) != CAIRO_STATUS_SUCCESS) {
        if (mask_surface) cairo_surface_destroy(mask_surface);
        return -3;
    }

    cairo_t *cr = cairo_create(mask_surface);
    if (!cr || cairo_status(cr) != CAIRO_STATUS_SUCCESS) {
        if (cr) cairo_destroy(cr);
        cairo_surface_destroy(mask_surface);
        return -4;
    }

    cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);

    PangoLayout *layout = create_layout(text, font_size, box_width, 1);
    if (!layout) {
        cairo_destroy(cr);
        cairo_surface_destroy(mask_surface);
        return -5;
    }

    int text_width = 0;
    int text_height = 0;
    pango_layout_get_pixel_size(layout, &text_width, &text_height);
    (void)text_width;

    pango_cairo_update_layout(cr, layout);
    cairo_set_source_rgba(cr, 1.0, 1.0, 1.0, 1.0);
    double y_offset = (double)(box_height - text_height) / 2.0;
    if (y_offset < 0.0) y_offset = 0.0;
    cairo_move_to(cr, 0.0, y_offset);
    pango_cairo_show_layout(cr, layout);

    cairo_surface_flush(mask_surface);
    unsigned char *mask = cairo_image_surface_get_data(mask_surface);
    int mask_stride = cairo_image_surface_get_stride(mask_surface);

    if (mask && mask_stride > 0) {
        const int left = x_right - box_width;
        const unsigned int fg_r = (unsigned int)clamp_int(red, 0, 255);
        const unsigned int fg_g = (unsigned int)clamp_int(green, 0, 255);
        const unsigned int fg_b = (unsigned int)clamp_int(blue, 0, 255);

        for (int y = 0; y < box_height; y++) {
            const int py = y_top + y;
            if (py < 0 || py >= img_height) continue;

            const unsigned char *mask_row = mask + (size_t)y * (size_t)mask_stride;
            uint8_t *rgb_row = rgb + (size_t)py * (size_t)stride;

            for (int x = 0; x < box_width; x++) {
                const int px = left + x;
                if (px < 0 || px >= img_width) continue;

                const unsigned int alpha = mask_row[x];
                if (alpha == 0) continue;

                uint8_t *pixel = rgb_row + (size_t)px * 3U;
                const unsigned int inv = 255U - alpha;
                pixel[0] = (uint8_t)((pixel[0] * inv + fg_r * alpha + 127U) / 255U);
                pixel[1] = (uint8_t)((pixel[1] * inv + fg_g * alpha + 127U) / 255U);
                pixel[2] = (uint8_t)((pixel[2] * inv + fg_b * alpha + 127U) / 255U);
            }
        }
    }

    g_object_unref(layout);
    cairo_destroy(cr);
    cairo_surface_destroy(mask_surface);
    return 0;
}
