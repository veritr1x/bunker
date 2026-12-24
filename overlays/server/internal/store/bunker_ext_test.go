package store

import (
	"reflect"
	"testing"
)

// The save is written only when Equal sees a change (sqlite's diffAndSave), so
// a field Equal leaves out is lost whenever nothing else changes with it.
func TestExtStateEqualComparesEverySavedField(t *testing.T) {
	typ := reflect.TypeFor[ExtState]()
	for i := range typ.NumField() {
		f := typ.Field(i)
		if f.Tag.Get("json") == "-" {
			continue // never saved
		}
		var changed ExtState
		if !setAny(reflect.ValueOf(&changed).Elem().Field(i)) {
			t.Fatalf("%s: the test cannot change a %s", f.Name, f.Type)
		}
		if changed.Equal(ExtState{}) || (ExtState{}).Equal(changed) {
			t.Errorf("Equal does not see a change of %s, so it would not be saved", f.Name)
		}
		if !changed.Equal(changed.Clone()) {
			t.Errorf("%s: a copy differs from its original", f.Name)
		}
	}
}

// setAny gives v some value other than its zero value.
func setAny(v reflect.Value) bool {
	switch v.Kind() {
	case reflect.Bool:
		v.SetBool(true)
	case reflect.Int32, reflect.Int64:
		v.SetInt(7)
	case reflect.String:
		v.SetString("x")
	case reflect.Map:
		key, elem := reflect.New(v.Type().Key()).Elem(), reflect.New(v.Type().Elem()).Elem()
		if !setAny(key) || !setAny(elem) {
			return false
		}
		v.Set(reflect.MakeMap(v.Type()))
		v.SetMapIndex(key, elem)
	case reflect.Slice:
		elem := reflect.New(v.Type().Elem()).Elem()
		if !setAny(elem) {
			return false
		}
		v.Set(reflect.Append(v, elem))
	case reflect.Struct:
		for i := range v.NumField() {
			if v.Field(i).CanSet() && setAny(v.Field(i)) {
				return true
			}
		}
		return false
	default:
		return false
	}
	return true
}
