import { useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { nameProblem } from '@/lib/crates';
import { space } from '@/lib/theme';
import { Button } from './button';
import { Field } from './field';

type Props = {
  name?: string; // the name now, when a crate is renamed
  button: string;
  problem?: string; // why a good name isn't enough
  onSave: (name: string) => void;
};

/** The name of a new crate, or a new name for an old one. Goes into a Sheet. */
export function NameForm({ name: before = '', button, problem, onSave }: Props) {
  const [name, setName] = useState(before);
  const [error, setError] = useState(problem);

  const saved = useRef(false); // the sheet needs a moment to close, and a second tap is quick
  function save() {
    if (saved.current) return;
    const found = problem ?? nameProblem(name);
    setError(found);
    if (found) return;
    saved.current = true;
    onSave(name.trim());
  }

  return (
    <View style={styles.form}>
      <Field
        label="Name"
        value={name}
        onChangeText={(text) => {
          setName(text);
          setError(problem);
        }}
        error={error}
        autoFocus
        selectTextOnFocus
        autoCapitalize="sentences"
        returnKeyType="done"
        submitBehavior="submit" // the keyboard stays when the name is wrong
        onSubmitEditing={save}
      />
      <Button kind="primary" title={button} onPress={save} />
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: space[4], paddingTop: space[2], paddingHorizontal: 20 },
});
