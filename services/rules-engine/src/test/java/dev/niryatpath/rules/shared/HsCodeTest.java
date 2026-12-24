package dev.niryatpath.rules.shared;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class HsCodeTest {

    @Test
    void ignoresDotsAndSpaces() {
        assertThat(new HsCode("6109.10 00")).isEqualTo(new HsCode("61091000"));
    }

    @ParameterizedTest
    @CsvSource({
        "610910, 61-63, true",
        "610910, 6101-6117, true",
        "610910, 62, false",
        "610910, 610910, true",
        "200840, 200819-200880, true",
        "200891, 200819-200880, false",
        "64, 6406, false",
    })
    void matchesPrefixesAndRanges(String code, String spec, boolean expected) {
        assertThat(new HsCode(code).matches(spec)).isEqualTo(expected);
    }

    @Test
    void rejectsNonsense() {
        assertThatThrownBy(() -> new HsCode("x")).isInstanceOf(IllegalArgumentException.class);
    }
}
