// helmlite: a tiny, dependency-free renderer for the InsuraSafe Helm charts, used in CI/sandboxes where the
// helm binary is unavailable. Supports the template functions our charts use (include, toYaml, nindent, indent,
// quote, default, required, trunc, trimSuffix, lower, toJson). Values are passed as merged JSON.
// Usage: go run . <chartDir> <values.json> <releaseName>
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"text/template"
)

func toYaml(v interface{}) string { var b strings.Builder; writeYaml(&b, v, 0); return strings.TrimRight(b.String(), "\n") }

func scalar(v interface{}) string {
	switch t := v.(type) {
	case nil:
		return "null"
	case string:
		bs, _ := json.Marshal(t)
		return string(bs)
	case float64:
		if t == float64(int64(t)) {
			return fmt.Sprintf("%d", int64(t))
		}
		return fmt.Sprintf("%v", t)
	default:
		return fmt.Sprintf("%v", t)
	}
}

func writeYaml(b *strings.Builder, v interface{}, ind int) {
	pad := strings.Repeat("  ", ind)
	switch t := v.(type) {
	case map[string]interface{}:
		if len(t) == 0 {
			b.WriteString(pad + "{}\n")
			return
		}
		keys := make([]string, 0, len(t))
		for k := range t {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		for _, k := range keys {
			switch c := t[k].(type) {
			case map[string]interface{}, []interface{}:
				if (isMap(c) && len(c.(map[string]interface{})) == 0) || (!isMap(c) && len(c.([]interface{})) == 0) {
					if isMap(c) { b.WriteString(fmt.Sprintf("%s%s: {}\n", pad, k)) } else { b.WriteString(fmt.Sprintf("%s%s: []\n", pad, k)) }
					continue
				}
				b.WriteString(fmt.Sprintf("%s%s:\n", pad, k))
				writeYaml(b, c, ind+1)
			default:
				b.WriteString(fmt.Sprintf("%s%s: %s\n", pad, k, scalar(c)))
			}
		}
	case []interface{}:
		for _, it := range t {
			var sub strings.Builder
			writeYaml(&sub, it, 0)
			lines := strings.Split(strings.TrimRight(sub.String(), "\n"), "\n")
			for i, l := range lines {
				if i == 0 {
					b.WriteString(pad + "- " + l + "\n")
				} else {
					b.WriteString(pad + "  " + l + "\n")
				}
			}
		}
	default:
		b.WriteString(pad + scalar(t) + "\n")
	}
}

func isMap(v interface{}) bool { _, ok := v.(map[string]interface{}); return ok }

func empty(v interface{}) bool {
	switch t := v.(type) {
	case nil:
		return true
	case string:
		return t == ""
	case bool:
		return !t
	case float64:
		return t == 0
	case map[string]interface{}:
		return len(t) == 0
	case []interface{}:
		return len(t) == 0
	}
	return false
}

func main() {
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: helmlite <chartDir> <values.json> <release>")
		os.Exit(2)
	}
	chart, valuesFile, release := os.Args[1], os.Args[2], os.Args[3]
	raw, err := os.ReadFile(valuesFile)
	if err != nil {
		panic(err)
	}
	var values map[string]interface{}
	if err := json.Unmarshal(raw, &values); err != nil {
		panic(err)
	}
	root := template.New("root")
	funcs := template.FuncMap{
		"toYaml":     toYaml,
		"toJson":     func(v interface{}) string { b, _ := json.Marshal(v); return string(b) },
		"nindent":    func(n int, s string) string { p := strings.Repeat(" ", n); return "\n" + p + strings.ReplaceAll(s, "\n", "\n"+p) },
		"indent":     func(n int, s string) string { p := strings.Repeat(" ", n); return p + strings.ReplaceAll(s, "\n", "\n"+p) },
		"quote":      func(v interface{}) string { return scalar(fmt.Sprintf("%v", strings.TrimSuffix(strings.TrimPrefix(scalarPlain(v), ""), ""))) },
		"default":    func(d interface{}, v interface{}) interface{} { if empty(v) { return d }; return v },
		"required":   func(msg string, v interface{}) (interface{}, error) { if empty(v) { return nil, fmt.Errorf(msg) }; return v, nil },
		"trunc":      func(n int, s string) string { if len(s) > n { return s[:n] }; return s },
		"trimSuffix": func(suf, s string) string { return strings.TrimSuffix(s, suf) },
		"lower":      strings.ToLower,
		"include": func(name string, data interface{}) (string, error) {
			var buf bytes.Buffer
			err := root.ExecuteTemplate(&buf, name, data)
			return buf.String(), err
		},
	}
	root.Funcs(funcs)
	files, _ := filepath.Glob(filepath.Join(chart, "templates", "*"))
	sort.Strings(files)
	for _, f := range files {
		b, _ := os.ReadFile(f)
		if _, err := root.New(filepath.Base(f)).Parse(string(b)); err != nil {
			fmt.Fprintf(os.Stderr, "parse %s: %v\n", f, err)
			os.Exit(1)
		}
	}
	data := map[string]interface{}{
		"Values":  values,
		"Release": map[string]interface{}{"Name": release, "Service": "Helm", "Namespace": "insurasafe"},
		"Chart":   map[string]interface{}{"Name": filepath.Base(chart)},
	}
	for _, f := range files {
		name := filepath.Base(f)
		if strings.HasPrefix(name, "_") {
			continue
		}
		var buf bytes.Buffer
		if err := root.ExecuteTemplate(&buf, name, data); err != nil {
			fmt.Fprintf(os.Stderr, "render %s: %v\n", name, err)
			os.Exit(1)
		}
		out := strings.TrimSpace(buf.String())
		if out != "" {
			fmt.Printf("---\n# Source: %s/templates/%s\n%s\n", filepath.Base(chart), name, out)
		}
	}
}

func scalarPlain(v interface{}) string {
	if f, ok := v.(float64); ok && f == float64(int64(f)) {
		return fmt.Sprintf("%d", int64(f))
	}
	if v == nil {
		return ""
	}
	return fmt.Sprintf("%v", v)
}
